"""Desk and external callers share the same request and replay boundary."""

import json

import frappe

from .. import posting_workflow as wf
from ..configuration import BILL, authorized, settings_for
from ..controls import FINANCE
from ..payment_replay import once
from ..receipts import RECEIPT
from . import events, matching, reallocation, refunds
from .common import REALLOC, REFUND, REVERSAL, Source, access, decide, require, save, source, steps


def locate(account, original, external):
    """Locate and lock a posted source receipt by account and original transaction code."""
    bill = authorized(BILL, account, lock=True)
    access(bill, external)
    rows = frappe.db.get_values(
        RECEIPT,
        dict(paybill=bill.name, company=bill.company, transaction_id=original),
        ["name"],
        limit=2,
        for_update=True,
    )
    if len(rows) == 1 and frappe.db.get_value(
        FINANCE["matching"], rows[0][0], "entry", for_update=True
    ):
        return source(rows[0][0], external)
    return Source(None, bill, settings_for(bill.company, bill.environment, lock=True), None, None)


def submit(op, key, receipt, data, external=False):
    """Validate and idempotently submit a finance operation, returning its current status."""
    require(op in FINANCE and isinstance(data, dict), "Choose a finance operation.")
    require(
        all(
            isinstance(v, str)
            or k == "targets"
            and isinstance(v, dict)
            or k == "alternate"
            and type(v) in (int, bool)
            for k, v in data.items()
        ),
        "Check the finance request fields.",
    )
    if op == "reversal":
        ctx = locate(data["account"], data["original"], external)
    else:
        ctx = source(receipt, external, op == "matching")

    def perform():
        if op == "matching":
            return matching.propose(ctx, data["entry"], data["reason"])
        if op == "reallocation":
            require(
                str(ctx.entry.modified) == data["revision"],
                "Refresh the payment before allocating.",
            )
            if not external and data.get("correct_customer"):
                return reallocation.correction(ctx, data["correct_customer"], data["reason"])
            return reallocation.propose(ctx, data["targets"], data["reason"])
        if op == "refund":
            return refunds.request(
                ctx,
                data["amount"],
                data["reason"],
                data["destination"],
                data["evidence"],
                data.get("credit_note"),
                data.get("alternate", False),
            )
        return events.reversal(
            ctx, data["original"], data["code"], data["event_date"], data["amount"], data["reason"]
        )

    name = once(key, ["finance", op, receipt, data], perform, company=ctx.bill.company)
    return status(op, name, external)


def status(op, name, external=False):
    """Return scoped status, revision, outcome and permitted actions for a finance request."""
    require(op in FINANCE, "Choose a finance operation.")
    doc = authorized(FINANCE[op], name)
    if op == "matching":
        ctx = source(name, external, True, lock=False)
        bill = ctx.bill
    else:
        bill = authorized(BILL, doc.account)
        access(bill, external)
    if external:
        for kind, link in (
            ("Weft Verified Receipt", doc.receipt),
            ("Payment Entry", doc.get("source_entry")),
            ("Customer", doc.customer),
        ):
            if link:
                authorized(kind, link)
    if doc.company != bill.company or (external and doc.proposed_by != frappe.session.user):
        raise frappe.PermissionError
    result = dict(
        operation=op,
        request_id=name,
        status=doc.status,
        amount=str(doc.amount_kes),
        revision=str(doc.modified),
        verification=doc.get("verification"),
        suspended=bool(doc.get("conflict")),
    )
    outcome = doc.get("outcome") or doc.get("entry")
    if outcome and frappe.has_permission("Payment Entry", "read", doc=outcome):
        result["outcome"] = outcome
    result["next_action"] = next_action(doc)
    if not external:
        result["actions"] = [
            s["action"] for s in (matching.steps(doc) if op == "matching" else steps(doc))
        ]
    return result


def next_action(doc):
    """Return a short human-readable next step label for a finance request row."""
    if doc.get("conflict") and doc.get("resolution") and doc.status == "Awaiting approval":
        return "Review resolution"
    if doc.get("conflict") or doc.get("verification") == "Conflict":
        return "Investigate conflict"
    if (
        doc.doctype == REVERSAL
        and doc.verification == "Reported"
        and doc.receipt
        and doc.status != "Needs review"
    ):
        return "Verify reversal"
    if doc.doctype == REFUND and doc.status == "Approved":
        return "Start execution" if doc.recipient_confirmed_by else "Confirm recipient"
    return {
        "Needs review": "Investigate",
        "Match review": "Review match",
        "Awaiting approval": "Review",
        "Executing": "Check portal outcome",
        "Awaiting verification": "Verify refund",
        "Accounting retry": "Retry accounting",
        "Awaiting correction": "Link correction",
    }.get(doc.status, "")


def review(ctx, doc, action):
    if doc.doctype == REVERSAL:
        require(
            doc.verification == "Verified" and (not doc.conflict or doc.resolution),
            "Verify the reversal and resolve conflicts first.",
        )
    if doc.doctype == REVERSAL and doc.conflict:
        require(doc.status == "Awaiting approval", "Review the proposed resolution.")
    if not decide(doc, action):
        return
    if doc.doctype == REVERSAL and doc.conflict:
        release(ctx, doc)
    if doc.doctype == REALLOC:
        reallocation.apply(ctx, doc)
    elif doc.doctype == REFUND:
        refunds.validate(ctx, doc)
    elif doc.correction:
        save(doc, "Reviewed native correction", status="Resolved")
    else:
        events.attempt(ctx, doc)


def resolve(ctx, doc, reason, proof, correction=""):
    require(
        doc.doctype == REVERSAL
        and doc.conflict
        and doc.verification == "Verified"
        and reason.strip()
        and (not doc.resolution or doc.status == "Declined")
        and len(reason) <= 500,
        "Document this conflict resolution.",
    )
    file = refunds.evidence(proof, ctx)
    resolution_rows(ctx, doc, correction)

    pinned = json.loads(doc.policy_snapshot)
    pinned.pop("reviewers", None)
    pinned["resolver"] = frappe.session.user
    save(
        doc,
        "Resolution proposed " + file,
        resolution=reason,
        correction=correction or None,
        status="Awaiting approval",
        workflow_state=wf.START,
        requested_by=None,
        policy_snapshot=json.dumps(pinned),
    )


def resolution_rows(ctx, doc, correction):
    rows = events.overlapping(ctx)
    require(
        all(
            row.status
            in ("Approved", "Awaiting approval", "Completed", "Verified", "Accounting retry")
            for row in rows
        ),
        "Confirm all outstanding portal outcomes before resolution.",
    )
    completed = any(row.outcome or row.verification == "Verified" for row in rows)
    require(completed == bool(correction), "Link a correction only when a refund went out.")
    if completed:
        journal = authorized("Journal Entry", correction, lock=True)
        require(
            journal.company == doc.company
            and journal.docstatus == 1
            and not frappe.db.get_value(
                REVERSAL, dict(correction=journal.name, name=["!=", doc.name]), for_update=True
            )
            and journal.posting_date >= doc.event_date
            and len(journal.accounts) == 2
            and any(
                row.party_type == "Customer"
                and row.party == doc.customer
                and row.account == ctx.entry.paid_from
                and events.money(row.debit) == events.money(doc.amount_kes)
                for row in journal.accounts
            )
            and any(
                row.account == ctx.bill.collection_account
                and events.money(row.credit) == events.money(doc.amount_kes)
                for row in journal.accounts
            ),
            "Link the submitted correction for this customer.",
        )
    return rows


def release(ctx, doc):
    correction = doc.correction
    for row in resolution_rows(ctx, doc, correction):
        args = dict(conflict=0)
        if not row.outcome:
            if row.verification == "Verified":
                args.update(
                    status="Resolved",
                    reserved=0,
                    detail="Settled by reviewed correction " + correction,
                )
            else:
                args.update(status="Cancelled", reserved=0)
        save(row, "Finance resolved reversal " + doc.name, **args)
    save(doc, "Resolution approved", conflict=0)


def act(op, name, revision, action, data):
    """Execute a revision-checked staff decision, verification or accounting retry on a request."""
    require(op in FINANCE, "Choose a finance operation.")
    require(
        isinstance(data, dict) and all(isinstance(value, str) for value in data.values()),
        "Check the decision details.",
    )
    initial = authorized(FINANCE[op], name)
    if op == "reversal" and not initial.receipt:
        ctx = locate(initial.account, initial.original_code, False)
        require(ctx.entry, "Match the original payment first.")
    else:
        ctx = source(initial.receipt, matching=op == "matching")
    doc = authorized(FINANCE[op], name, lock=True)
    require(str(doc.modified) == revision, "This request changed. Reload before continuing.")
    if op == "matching":
        matching.decide(ctx, action)
        return
    require(
        doc.company == ctx.bill.company and doc.account == ctx.bill.name,
        "Check the linked account.",
    )
    if action == "Locate receipt" and op == "reversal" and not doc.receipt:
        require(
            ctx.receipt.transaction_id == doc.original_code
            and events.money(doc.amount_kes) == events.money(ctx.receipt.amount_kes),
            "Check reversal details.",
        )
        events.check_original(ctx, doc.name)
        save(
            doc,
            "Located original",
            receipt=ctx.receipt.name,
            source_entry=ctx.entry.name,
            customer=ctx.entry.party,
            status="Awaiting approval",
            detail="",
        )
        return
    require(
        doc.source_entry == ctx.entry.name and doc.customer == ctx.entry.party,
        "Check the payment link.",
    )
    if action == "Confirm recipient" and op == "refund":
        refunds.confirm(ctx, doc, **data)
        if doc.automatic and ctx.settings.auto_refund and not doc.alternate:
            from .payout import submit

            submit(ctx, doc, data["number"], automatic=True)
    elif action == "Send Refund" and op == "refund":
        from .payout import submit

        submit(ctx, doc, data["recipient"], automatic=False)
    elif action == "Link correction" and op == "reallocation":
        reallocation.link(ctx, doc, **data)
    elif action == "Confirm failed transfer" and op == "refund":
        events.failed(ctx, doc, **data)
    elif action == "Resolve conflict" and op == "reversal":
        resolve(ctx, doc, **data)
    elif action == "Report transfer" and op == "refund":
        events.report_refund(ctx, doc, **data)
    elif action == "Dismiss report" and op == "reversal":
        events.dismiss(ctx, doc, **data)
    elif action == "Verify" and op in ("refund", "reversal"):
        events.verify(ctx, doc, **data)
    elif doc.get("conflict") and not (op == "reversal" and doc.resolution):
        frappe.throw(frappe._("Finance must resolve the conflict first."))
    elif action == "Start execution" and op == "refund":
        refunds.begin(ctx, doc, data["recipient"])
    elif action == "Cancel request" and op == "refund":
        refunds.cancel(doc)
    elif (
        action == "Retry accounting"
        and op in ("refund", "reversal")
        and doc.status == "Accounting retry"
    ):
        events.attempt(ctx, doc)
    else:
        review(ctx, doc, action)
    if (
        op == "refund"
        and doc.status == "Verified"
        and doc.verification == "Verified"
        and not doc.conflict
    ):
        events.attempt(ctx, doc)
