"""Serialize receipt ownership across native POS, external checkouts and finance."""

from datetime import timedelta
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from . import posting_workflow
from .checkout_search import eligible, suffix_count
from .controls import CLAIM, blocked, notify_account
from .payment_replay import digest
from .payment_scope import remaining, total
from .policies.checkout import confirmation, split
from .receipt_records import append_record
from .receipts import RECEIPT


def fingerprint(doc):
    """Hash checkout sale scope, total and line items to detect draft mutations before submit."""
    return digest(
        doc.company,
        doc.customer,
        doc.pos_profile,
        doc.currency,
        doc.get("branch"),
        format(total(doc), ".2f"),
        [
            (
                i.item_code,
                format(Decimal(str(i.qty)).normalize(), "f"),
                format(Decimal(str(i.rate)).normalize(), "f"),
            )
            for i in doc.items
        ],
    )


def expiry(ctx):
    return now_datetime() + timedelta(minutes=ctx.settings.reservation_minutes or 5)


def notify(actor):
    frappe.publish_realtime("weft.payment.changed", {}, user=actor, after_commit=True)


def summary(row):
    """Build the client-facing reservation summary dictionary for a Weft Checkout Claim."""
    return dict(
        reservation=row.name,
        generation=row.generation,
        status=row.status,
        applied=row.applied,
        excess=row.excess,
        mode=row.mode,
        expires=str(row.expires),
        sale=row.sale,
    )


def update(row, **changes):
    changes["history"] = (
        row.history or ""
    ) + f"{now_datetime()} · {frappe.session.user} · {changes.get('status', 'Updated')}\n"
    frappe.db.set_value(CLAIM, row.name, changes)
    notify_account(row.company, row.account)
    return summary(frappe.get_doc(CLAIM, row.name))


def validate_owner(ctx, row, generation):
    """Verify the active user, sale, account, POS Profile and generation own the reservation."""
    if (row.actor, row.sale_type, row.sale, row.account, row.profile, row.generation) != (
        frappe.session.user,
        ctx.sale.doctype,
        ctx.sale.name,
        ctx.account.name,
        ctx.sale.pos_profile,
        generation,
    ):
        raise frappe.PermissionError


def check_rule(ctx, op):
    if blocked(ctx.settings, ctx.account, op) or posting_workflow.has_active_workflow():
        frappe.throw(_("Review the payment workflow before proceeding."))


def reserve(ctx, receipt, code):
    """Lock and temporarily reserve a verified receipt for an open checkout draft."""
    row = frappe.get_doc(RECEIPT, receipt, for_update=True)
    if (
        row.company != ctx.sale.company
        or row.paybill != ctx.account.name
        or not eligible(ctx, row)
        or get_datetime(row.creation)
        < now_datetime() - timedelta(minutes=ctx.grant.lookback_minutes)
    ):
        frappe.throw(_("Payment unavailable."))
    linked = frappe.db.exists("Weft STK Request", dict(receipt_key=row.name, status="Verified"))
    if not linked and not confirmation(
        row.transaction_id,
        code,
        partial=ctx.settings.confirmation_code == "Last four",
        matches=suffix_count(ctx, code) if len(code) == 4 else 0,
    ):
        frappe.throw(_("Confirm the payment using the complete receipt code."))
    balance = remaining(ctx.sale)
    if balance <= 0:
        frappe.throw(_("No balance remains."))
    applied, excess = split(Decimal(row.amount_kes), balance)
    if not ctx.grant.allow_split and applied != total(ctx.sale):
        frappe.throw(_("Split payments are disabled."))
    return create(ctx, row.name, "excess" if excess else "checkout", applied, excess, row.name)


def create(ctx, key, op, applied, excess, receipt=None):
    check_rule(ctx, op)
    if ctx.settings.paused or ctx.settings.pending_review or ctx.account.pending_review:
        frappe.throw(_("Payment requests are paused."))
    old = frappe.db.get_value(CLAIM, key, ["status", "history"], as_dict=True, for_update=True)
    if old and old.status not in ("Released", "Declined"):
        frappe.throw(_("This payment is already held."))
    review = ctx.settings.get(op + "_review") or (op == "excess" and ctx.settings.checkout_review)
    fields = dict(
        company=ctx.sale.company,
        account=ctx.account.name,
        actor=frappe.session.user,
        sale_type=ctx.sale.doctype,
        sale=ctx.sale.name,
        profile=ctx.sale.pos_profile,
        operation=op,
        receipt=receipt,
        applied=format(applied, ".2f"),
        excess=format(excess, ".2f"),
        mode=ctx.account.mode_of_payment,
        generation=frappe.generate_hash(length=24),
        expires=expiry(ctx),
        fingerprint=fingerprint(ctx.sale),
        status="Reserved",
        policy_snapshot=posting_workflow.snapshot(ctx.settings, op) if review else None,
        requested_by=None,
        workflow_state=None,
        history=(old.history if old else "")
        + f"{now_datetime()} · {frappe.session.user} · Reserved · {ctx.sale.name}\n",
    )
    if old:
        frappe.db.set_value(CLAIM, key, fields)
    else:
        append_record(CLAIM, key, **fields)
    notify_account(ctx.sale.company, ctx.account.name)
    return summary(frappe.get_doc(CLAIM, key))


def fallback(ctx, request):
    row = frappe.get_doc("Weft STK Request", request, for_update=True)
    if (
        row.status not in ("Needs reconciliation", "Unconfirmed")
        or row.account != ctx.account.name
        or (row.pos_invoice or row.invoice) != ctx.sale.name
        or bool(row.pos_invoice) != (ctx.sale.doctype == "POS Invoice")
    ):
        raise frappe.PermissionError
    return create(ctx, digest("fallback", request), "fallback", Decimal(0), Decimal(0))


def change(ctx, key, generation, action):
    row = frappe.get_doc(CLAIM, key, for_update=True)
    validate_owner(ctx, row, generation)
    if row.status not in ("Reserved", "Awaiting approval", "Matched", "Approved"):
        frappe.throw(_("Reservation no longer active."))
    if action == "release":
        return update(row, status="Released")
    if get_datetime(row.expires) <= now_datetime() or row.fingerprint != fingerprint(ctx.sale):
        frappe.throw(_("Checkout changed or expired. Reserve again."))
    if action == "renew":
        frappe.db.set_value(CLAIM, key, "expires", expiry(ctx), update_modified=False)
        return summary(frappe.get_doc(CLAIM, key))
    if action != "match" or row.status != "Reserved":
        raise frappe.PermissionError
    check_rule(ctx, row.operation)
    if row.policy_snapshot:
        import json

        # The authenticated cashier is the maker of a built-in two-person review.
        snapshot = json.loads(row.policy_snapshot)
        if (
            "template" not in snapshot
            and snapshot["steps"][0]["next_state"] == posting_workflow.CHECK
        ):
            return update(
                row,
                status="Awaiting approval",
                workflow_state=posting_workflow.CHECK,
                requested_by=row.actor,
            )
        return update(row, status="Awaiting approval", workflow_state=posting_workflow.START)
    return update(row, status="Matched")


def expire():
    for key in frappe.get_all(
        CLAIM,
        filters=dict(
            expires=["<=", now_datetime()],
            status=["in", ["Reserved", "Awaiting approval", "Matched", "Approved"]],
        ),
        pluck="name",
        limit_page_length=100,
    ):
        frappe.enqueue(
            "weft_mpesa.checkout.expire_one", key=key, job_id="expiry-" + key, deduplicate=True
        )


def expire_one(key):
    row = frappe.get_doc(CLAIM, key)
    state = frappe.db.get_value(row.sale_type, row.sale, "docstatus", for_update=True)
    current = frappe.get_doc(CLAIM, key, for_update=True)
    if (
        state in (None, 0, 2)
        and current.generation == row.generation
        and current.status in ("Reserved", "Matched", "Awaiting approval", "Approved")
        and get_datetime(current.expires) <= now_datetime()
    ):
        update(current, status="Released")
