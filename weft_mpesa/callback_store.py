"""Narrow sandbox service access. No session impersonation or credential reads."""

import hashlib
import json

import frappe

from weft_mpesa.environment import provisioned, selected

from . import activation, stk_service, transactions
from .configuration import BILL, COMPANY, effective
from .daraja.callbacks import Notice
from .policies.references import Decision, decide, decide_till, valid_reference
from .policies.settings import DEFAULTS
from .routing import target_for


def sandbox_bill(stk: bool, *, lock: bool):
    """Site operators pin a single receiver per channel. Never route by guest input."""
    name = frappe.conf.get("weft_sandbox_stk" if stk else "weft_sandbox_c2b")
    if not isinstance(name, str) or not name:
        return None
    return receiver(name, lock=lock) if selected() == "Sandbox" else None


def receiver(name: str, *, lock: bool):
    bill = frappe.db.get_value(
        BILL,
        {"name": name, "environment": selected()},
        [
            "name",
            "company",
            "shortcode",
            "account_type",
            "branch",
            "external_validation",
            "activation_state",
            "environment",
            "collection_account",
            "mode_of_payment",
            "suspense_account",
            "shared_account",
            "callback_base_url",
            "registration_time",
            "registration_status",
            "stk_shortcode",
            "activation_approval",
            *DEFAULTS,
        ],
        # Serialize inbox writes on the configured M-Pesa account. Validation stays lock-free.
        for_update=lock,
        as_dict=True,
    )

    return bill if bill and provisioned(bill) else None


def _candidate(bill, reference):
    row = frappe.db.get_value(
        "Weft Payment Reference",
        {"company": bill.company, "payment_reference": reference},
        ["payment_reference", "customer", "invoice"],
        as_dict=True,
    )
    if not row or row.payment_reference != reference:
        return None
    if not frappe.db.exists("Customer", {"name": row.customer, "disabled": 0}):
        return None
    invoice = None
    if row.invoice:
        fields = [
            "name",
            "customer",
            "company",
            "docstatus",
            "currency",
            "is_return",
            "outstanding_amount",
        ]
        if bill.branch:
            if not frappe.get_meta("Sales Invoice").has_field("branch"):
                return None
            fields.append("branch")
        invoice = frappe.db.get_value(
            "Sales Invoice",
            {"name": row.invoice, "company": bill.company, "customer": row.customer},
            fields,
            as_dict=True,
        )
        if not invoice:
            return None
    return target_for(bill, reference, row, invoice)


def validation_decision(bill, notice: Notice) -> Decision:
    """Evaluate scoped records without network calls or ledger writes."""
    if (
        bill.account_type != "Till" and not valid_reference(notice.reference, 20)
    ) or notice.amount is None:
        return Decision(notice.reference, "Reject", rejection="reference")
    settings = frappe.db.get_value(
        COMPANY,
        {"company": bill.company, "environment": selected()},
        [
            "paused",
            "activation_revision",
            "advance_approval",
            "advance_posting",
            "fifo_order",
            *DEFAULTS,
        ],
        as_dict=True,
    )
    if not settings or settings.paused or not activation.active(bill, settings):
        return Decision(notice.reference, "Reject", rejection="disabled")
    policy = effective(settings, bill)
    if bill.account_type == "Till":
        return decide_till(notice.amount, policy)
    match = _candidate(bill, notice.reference)
    return decide(bill.company, notice.reference, notice.amount, [match] if match else [], policy)


def retain(bill, notice: Notice) -> None:
    """Use one primary key per distinct claim. Conflicts coexist for independent review."""
    fields = dict(
        company=bill.company,
        paybill=bill.name,
        shortcode=bill.shortcode,
        channel="STK" if notice.checkout else "C2B",
        transaction_id=notice.transaction,
        payment_reference=notice.reference,
        amount_kes=format(notice.amount, ".2f") if notice.amount else "",
        checkout_id=notice.checkout,
        merchant_id=notice.merchant,
        result_code=notice.code,
    )
    digest = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    # Frappe commits successful POSTs before sending the response. The primary key
    # serializes simultaneous retries without a check-then-insert race.
    frappe.get_doc(doctype="Weft Sandbox Notice", **fields).insert(
        set_name=digest,
        ignore_permissions=True,
        ignore_if_duplicate=True,
    )
    from .evidence_match import wake

    payment = transactions.from_notice(frappe._dict(fields))
    transactions.record(payment)
    wake(payment)
    stk_service.correlate(bill, notice)
