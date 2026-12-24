"""Process committed receipts under the same locks for workers and Desk."""

import json
from dataclasses import asdict

import frappe

from . import confirmations, extensions, posting_access, posting_entry, posting_workflow
from .configuration import BILL, authorized, effective, settings_for
from .controls import CLAIM, blocked
from .environment import selected
from .posting_target import proposal
from .posting_workflow import POSTING, START
from .receipt_records import append_record
from .receipts import RECEIPT
from .transactions import REGISTER, from_verified


def _scope(name, *, lock=True):
    receipt = authorized(RECEIPT, name)
    authorized("Company", receipt.company)
    bill = authorized(BILL, receipt.paybill, lock=lock)
    # Match receipt verification lock order.
    if lock:
        receipt = authorized(RECEIPT, name, lock=True)
    if bill.environment != selected() or (bill.company, bill.environment, bill.shortcode) != (
        receipt.company,
        receipt.environment,
        receipt.shortcode,
    ):
        raise frappe.PermissionError
    return receipt, bill, settings_for(receipt.company, receipt.environment, lock=lock)


def _eligible(receipt, bill, policy, doc):
    if frappe.db.get_value(CLAIM, receipt.name, "status", for_update=True) in (
        "Reserved",
        "Matched",
        "Awaiting approval",
        "Completed",
        "Approved",
    ):
        return None
    target = doc.proposed_invoice
    requests = frappe.db.get_values(
        "Weft STK Request",
        dict(receipt_key=receipt.name),
        [
            "invoice",
            "pos_invoice",
            "status",
            "sales_order",
            "order_snapshot",
            "order_customer",
            "account",
            "company",
            "amount_kes",
            "checkout",
            "merchant",
            "transaction_id",
        ],
        as_dict=True,
        for_update=True,
        limit=2,
    )
    if len(requests) > 1:
        return None
    request = requests[0] if requests else None
    if request:
        if request.pos_invoice or request.status != "Verified":
            return None
        target = target or request.invoice
    if request and request.sales_order:
        if target or request.invoice:
            return None
        if doc.sales_order and doc.sales_order != request.sales_order:
            return None
        if not doc.sales_order:
            doc.sales_order = request.sales_order
            _save(doc.name, sales_order=request.sales_order)
    if bill.account_type == "Till" and not target and not doc.sales_order:
        # Direct Till references are incidental and cannot establish a customer.
        return None
    payment = from_verified(receipt)
    facts = frappe.db.get_value(
        REGISTER, payment.name, ["status", "receipt"], as_dict=True, for_update=True
    )
    if not facts or facts.status != "Verified" or facts.receipt != receipt.name:
        return None
    if frappe.db.get_value(
        "Payment Entry",
        dict(company=bill.company, reference_no=receipt.transaction_id, docstatus=["!=", 2]),
        for_update=True,
    ):
        return None
    if doc.sales_order:
        from .order_posting import propose

        return (
            propose(request, receipt, bill)
            if request and request.sales_order == doc.sales_order
            else None
        )
    invoice = authorized("Sales Invoice", target, lock=True) if target else None
    if invoice and (
        invoice.company != bill.company
        or invoice.is_pos
        or invoice.docstatus != 1
        or invoice.outstanding_amount <= 0
    ):
        return None
    return proposal(receipt, bill, policy, invoice)


def _save(key, **changes):
    frappe.db.set_value(POSTING, key, changes)
    return key


def post_in_worker(receipt_key: str):
    """Retry only this job's transaction. The verified receipt is already committed."""
    from .recovery import attempt_post

    for attempt in range(3):
        try:
            return attempt_post(receipt_key)
        except frappe.QueryDeadlockError:
            frappe.db.rollback()
            if attempt == 2:
                raise


def process(name: str, action: str = "", modified: str = ""):
    receipt, bill, settings = _scope(name)
    if not frappe.db.get_value(POSTING, name, "name", for_update=True):
        append_record(
            POSTING,
            name,
            company=receipt.company,
            receipt=name,
            transaction_id=receipt.transaction_id,
            amount_kes=receipt.amount_kes,
            status="Ready",
        )
    doc = authorized(POSTING, name, lock=True)
    if action and (
        str(doc.modified) != modified
        or action not in [step["action"] for step in posting_access.choices(doc)]
    ):
        raise frappe.PermissionError
    if (
        doc.candidate_entry
        or doc.entry
        or doc.status in ("Declined", "POS settled", "POS excess review")
    ):
        return name
    if posting_workflow.has_active_workflow():
        return _hold(
            name,
            "An active site workflow conflicts with company posting. Ask an administrator to review it.",
        )
    policy = effective(settings, bill)
    allocation = _eligible(receipt, bill, policy, doc)
    operation = "advance" if doc.sales_order else "unmatched" if doc.proposed_invoice else "invoice"
    if blocked(settings, bill, operation):
        return _save(
            name, status="Upgrade review", detail="Confirm company approval rules before posting."
        )
    if doc.proposed_invoice:
        policy["posting"] = "Review first"
    if not allocation:
        if doc.sales_order:
            return _hold(name, "Check the order, customer, remaining advance and verified receipt.")
        return _hold(name, "Check payment evidence, existing entries and invoice eligibility.")
    if doc.sales_order:
        policy["posting"] = (
            "Review first" if allocation.review else settings.advance_posting or policy["posting"]
        )
    dimensions = extensions.dimensions(
        bill.company, allocation.scope.customer, receipt.name, allocation.plan.invoice
    )
    if dimensions is None:
        return _hold(name, "Check companion app restrictions and dimensions.")
    if _prepare_allocation(doc, bill, settings, policy, allocation, operation, dimensions):
        return name
    if doc.policy_snapshot:
        if (
            doc.proposed_by == frappe.session.user
            and action
            and doc.requested_by
            and doc.requested_by != doc.proposed_by
        ):
            raise frappe.PermissionError
        if not action or not posting_workflow.transition(doc, action):
            return name
    from .live import changed

    entry = posting_entry.submit(receipt, bill, allocation, dimensions)
    for request in frappe.get_all(
        "Weft STK Request",
        filters=dict(receipt_key=name, status="Verified"),
        fields=["name", "owner", "invoice", "sales_order", "payment_request"],
        limit_page_length=2,
    ):
        frappe.db.set_value("Weft STK Request", request.name, "status", "Paid")
        changed(request)
    return _save(
        name,
        entry=entry,
        status="Posted",
        retry_at=None,
        **confirmations.pending(policy, allocation.plan),
    )


def _hold(name, reason):
    return _save(
        name,
        status="Needs review",
        detail=reason,
        proposal=None,
        customer=None,
        invoice=None,
        allocated=None,
        credit=None,
        workflow_state=None,
        requested_by=None,
    )


def _prepare_allocation(doc, bill, settings, policy, allocation, operation, dimensions):
    """Return true if the proposed split needs a new approval before submitting."""
    plan = allocation.plan
    parts = [asdict(allocation), bill.collection_account, bill.mode_of_payment]
    if dimensions:
        parts.append(sorted(dimensions.items()))
    signature = json.dumps(parts, default=str)
    if doc.proposal != signature:
        review = bool(doc.policy_snapshot) or policy["posting"] == "Review first"
        _save(
            doc.name,
            proposal=signature,
            customer=allocation.scope.customer,
            invoice=plan.invoice,
            allocated=format(plan.applied, ".2f"),
            credit=format(plan.unallocated, ".2f"),
            detail=", ".join(plan.candidates),
            requested_by=None,
            policy_snapshot=posting_workflow.restart(doc.policy_snapshot)
            or (posting_workflow.snapshot(settings, operation) if review else None),
            workflow_state=START if review else None,
            status="Awaiting approval" if review else "Ready",
        )
        return review
    return False


@frappe.whitelist(methods=["POST"])
def prepare(receipt: str) -> str:
    """Retry posting or prepare an allocation proposal for a verified receipt from Desk."""
    from .recovery import attempt_post

    return attempt_post(receipt)


@frappe.whitelist(methods=["POST"])
def actions(name: str) -> list:
    """Return permitted workflow action labels for the active user on a Weft Posting."""
    doc = authorized(POSTING, name)
    authorized("Company", doc.company)
    return [step["action"] for step in posting_access.choices(doc)]


@frappe.whitelist(methods=["POST"])
def decide(name: str, action: str, modified: str) -> str:
    """Apply an approval or decline action on a Weft Posting guarded by its modified timestamp."""
    if not action:
        raise frappe.PermissionError
    return process(authorized(POSTING, name).receipt, action, modified)
