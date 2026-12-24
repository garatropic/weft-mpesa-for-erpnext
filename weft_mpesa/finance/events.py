"""External events are reports until independently verified. No transfer API."""

import re
from datetime import datetime

import frappe
from frappe.utils import getdate, now

from ..configuration import authorized
from ..payment_replay import digest
from ..policies.reconciliation import EAT, event_allowed
from ..posting_workflow import DONE
from . import accounting, refunds
from .common import REFUND, REVERSAL, create, money, parse, require, save


def identity(bill, code, event_date, *, funding=None):
    require(
        isinstance(code, str) and re.fullmatch("[A-Z0-9]{4,32}", code),
        "Check the provider reference.",
    )
    require(
        event_date and event_allowed(getdate(event_date), datetime.now(EAT)),
        "Check the transaction date.",
    )
    key = digest("external", bill.environment, funding or bill.shortcode, code)
    for kind in (REFUND, REVERSAL):
        require(
            not frappe.db.get_value(kind, dict(event_key=key), for_update=True),
            "This transaction is already recorded.",
        )
    return key


def report_refund(ctx, doc, code, event_date):
    require(
        doc.status == "Executing" and doc.operator == frappe.session.user,
        "Only the operator can record this attempt.",
    )
    require(
        code != ctx.receipt.transaction_id, "Enter the outgoing reference, not the source receipt."
    )
    key = identity(
        ctx.bill, code, event_date, funding=doc.funding_code if doc.transfer_attempt else None
    )
    save(
        doc,
        "Reported portal refund",
        provider_code=code,
        event_date=event_date,
        event_key=key,
        reported_by=frappe.session.user,
        verification="Reported",
        status="Awaiting verification",
    )


def check_original(ctx, exclude=""):
    require(
        not frappe.db.get_value(
            REVERSAL,
            dict(receipt=ctx.receipt.name, verification="Verified", name=["!=", exclude]),
            for_update=True,
        ),
        "Review the verified reversal for this receipt.",
    )
    require(
        not frappe.db.get_value(
            REVERSAL,
            dict(
                receipt=ctx.receipt.name,
                name=["!=", exclude],
                status=["not in", ["Declined", "Needs review"]],
            ),
            for_update=True,
        ),
        "Review the existing reversal for this payment.",
    )


def dismiss(ctx, doc, proof, reason):
    require(
        ctx.settings.manual_verification
        and doc.verification == "Reported"
        and doc.status in ("Needs review", "Awaiting approval")
        and not doc.conflict
        and frappe.session.user != doc.reported_by
        and reason.strip(),
        "A different person must independently rule out this report.",
    )
    file = refunds.evidence(proof, ctx)
    save(
        doc,
        "Ruled out reversal " + file,
        verification="Failed",
        status="Declined",
        verification_file=file,
        verified_by=frappe.session.user,
        verified_at=now(),
        detail=reason,
    )


def reversal(ctx, original, code, event_date, amount, reason):
    key = identity(ctx.bill, code, event_date)
    value = parse(amount)
    require(original and code != original, "Enter the distinct original receipt reference.")
    if ctx.receipt:
        check_original(ctx)
    name = create(
        ctx,
        "reversal",
        reason,
        provider_code=code,
        original_code=original,
        amount_kes=value,
        event_date=event_date,
        event_key=key,
        reported_by=frappe.session.user,
        verification="Reported",
    )
    if (
        not ctx.entry
        or ctx.receipt.transaction_id != original
        or money(ctx.receipt.amount_kes) != value
    ):
        frappe.db.set_value(
            REVERSAL,
            name,
            dict(status="Needs review", detail="Check the original payment and reversal amount."),
        )
    return name


def overlapping(ctx):
    names = frappe.db.get_values(
        REFUND,
        dict(receipt=ctx.receipt.name, status=["not in", ["Declined", "Cancelled", "Failed"]]),
        ["name"],
        for_update=True,
        limit=501,
    )
    require(len(names) < 501, "Review the refund history.")
    return [authorized(REFUND, row[0], lock=True) for row in names]


def suspend(ctx, doc):
    rows = overlapping(ctx)
    if not rows:
        return
    for row in rows:
        save(row, "Reversal conflict " + doc.name, conflict=1)
    save(doc, "Resolve overlapping refunds", conflict=1)


def verify(
    ctx, doc, proof, code, amount, original, shortcode, event_date, kind, recipient="", payer=""
):
    require(
        ctx.settings.manual_verification,
        "Independent portal verification is disabled. Keep this event pending.",
    )
    require(
        doc.verification == "Reported"
        and doc.status not in ("Needs review", "Declined", "Completed")
        and frappe.session.user not in (doc.reported_by, doc.get("operator")),
        "A different authorized person must check the portal.",
    )
    file = refunds.evidence(proof, ctx)
    matched = (
        kind == doc.doctype
        and code == doc.provider_code
        and parse(amount) == money(doc.amount_kes)
        and original == ctx.receipt.transaction_id
        and shortcode
        == (doc.get("funding_code") if doc.get("transfer_attempt") else ctx.bill.shortcode)
        and event_date
        and getdate(event_date) == getdate(doc.event_date)
    )
    if doc.doctype == REFUND:
        matched = (
            matched
            and refunds.recipient(recipient) == doc.destination_key
            and (doc.alternate or payer == recipient)
        )
    log = (
        doc.proof_log or ""
    ) + f"{now()} · {frappe.session.user} · Portal · {file} · {bool(matched)}\n"
    if not matched:
        save(
            doc,
            "Provider details differ",
            verification="Conflict",
            proof_log=log,
            detail="Investigate conflicting evidence.",
        )
        return
    save(
        doc,
        "Independently verified in portal",
        verification="Verified",
        verification_file=file,
        proof_log=log,
        verified_by=frappe.session.user,
        verified_at=now(),
    )
    if doc.doctype == REVERSAL:
        check_original(ctx, doc.name)
        suspend(ctx, doc)
    else:
        save(doc, "Ready for accounting", status="Verified")


def settle(ctx, doc):
    require(
        doc.workflow_state == DONE
        and doc.status in ("Approved", "Verified", "Accounting retry")
        and doc.verification == "Verified"
        and not doc.outcome
        and not doc.conflict,
        "Resolve verification, approval and conflicts before posting.",
    )
    require(
        not frappe.db.get_value(
            "Payment Entry",
            dict(company=doc.company, reference_no=doc.provider_code, docstatus=["!=", 2]),
            for_update=True,
        ),
        "Review the existing Payment Entry before posting.",
    )
    amount = money(doc.amount_kes)
    changes = {}
    if doc.doctype == REFUND:
        refunds.validate(ctx, doc)
        changes["reserved"] = 0
    else:
        require(
            not overlapping(ctx) and amount == money(ctx.receipt.amount_kes),
            "Resolve prior refunds or partial reversal first.",
        )
        check_original(ctx, doc.name)
        from .reallocation import clear

        clear(ctx, doc.name)
        accounting.reallocate(ctx.entry, {})
    outcome = accounting.pay(
        ctx.entry,
        ctx.bill,
        amount,
        doc.provider_code,
        doc.event_date,
        doc.get("credit_note"),
        funding=doc.get("funding_ledger") if doc.get("transfer_attempt") else None,
    )
    save(
        doc,
        "Posted " + outcome,
        status="Completed",
        outcome=outcome,
        detail="",
        retry_at=None,
        **changes,
    )


def attempt(ctx, doc):
    # Retain verified evidence even when a native validation or ledger write fails.
    frappe.db.savepoint("weft_finance")
    try:
        settle(ctx, doc)
    except frappe.QueryDeadlockError:
        raise
    except Exception:
        frappe.db.rollback(save_point="weft_finance")
        from .recovery import due

        doc.reload()
        save(
            doc,
            "Accounting failed",
            status="Accounting retry",
            attempts=(doc.attempts or 0) + 1,
            retry_at=due((doc.attempts or 0) + 1, ctx.settings.posting_retries or 3),
            detail="Check native balances and posting permissions. Retry accounting only.",
        )


def failed(ctx, doc, proof, reason, confirmation):
    require(
        ctx.settings.manual_verification
        and doc.status in ("Executing", "Awaiting verification")
        and doc.verification in (None, "", "Reported")
        and doc.operator != frappe.session.user
        and confirmation == "FAILED"
        and reason.strip(),
        "An independent final failure check is required.",
    )
    file = refunds.evidence(proof, ctx)
    save(
        doc,
        "Confirmed failed in portal " + file,
        status="Failed",
        verification="Failed",
        verification_file=file,
        verified_by=frappe.session.user,
        verified_at=now(),
        reserved=0,
        conflict=0,
        detail=reason,
    )
