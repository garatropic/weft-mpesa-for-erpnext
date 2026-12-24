"""Explicit v1 verbs. All payment changes use the same service as native checkout."""

from decimal import Decimal

import frappe
from frappe.rate_limiter import rate_limit

from weft_mpesa import checkout
from weft_mpesa.checkout_search import search as find
from weft_mpesa.controls import CLAIM
from weft_mpesa.payment_replay import once
from weft_mpesa.payment_scope import is_checkout, scope


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60)
def search(
    kind: str, sale: str, account: str, code: str = "", start: int = 0, limit: int = 20
) -> list:
    """Search eligible verified receipts for an open checkout draft within lookback bounds."""
    ctx = scope(kind, sale, account)
    if not is_checkout(ctx.sale) or ctx.sale.docstatus:
        raise frappe.PermissionError
    return find(ctx, code, start, limit)


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def get_receipt(kind: str, sale: str, account: str, receipt: str) -> dict:
    """Return checkout reservation summary or invoice/order posting status for one receipt."""
    ctx = scope(kind, sale, account)
    if not is_checkout(ctx.sale):
        row = frappe.db.get_value(
            "Weft Posting",
            {
                "company": ctx.sale.company,
                "receipt": receipt,
                "sales_order" if kind == "Sales Order" else "invoice": sale,
            },
            ["status", "entry", "allocated"],
            as_dict=True,
        )
        if not row or not frappe.db.exists(
            "Weft Verified Receipt", dict(name=receipt, paybill=account)
        ):
            raise frappe.PermissionError
        if (
            kind == "Sales Order"
            and row.entry
            and not frappe.has_permission("Payment Entry", doc=row.entry)
        ):
            row.entry = None
        return row
    row = frappe.get_doc(CLAIM, receipt)
    checkout.validate_owner(ctx, row, row.generation)
    return checkout.summary(row)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=15, seconds=60)
def reserve(
    kind: str, sale: str, account: str, receipt: str, code: str, idempotency_key: str
) -> dict:
    """Temporarily reserve a verified receipt for a checkout draft after confirming its code."""
    ctx = scope(kind, sale, account, "can_claim", lock=True, replay=True)
    return once(
        idempotency_key,
        ["reserve", kind, sale, account, receipt, code],
        lambda: checkout.reserve(ctx, receipt, code),
        company=ctx.sale.company,
        replay_only=bool(ctx.sale.docstatus),
    )


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60)
def alternative(kind: str, sale: str, account: str, request_id: str, idempotency_key: str) -> dict:
    """Request an alternative payment fallback when an STK prompt remains unresolved."""
    ctx = scope(kind, sale, account, "can_claim", lock=True, replay=True)
    return once(
        idempotency_key,
        ["alternative", kind, sale, account, request_id],
        lambda: checkout.fallback(ctx, request_id),
        company=ctx.sale.company,
        replay_only=bool(ctx.sale.docstatus),
    )


def _change(action, kind, sale, account, reservation, generation, idempotency_key):
    ctx = scope(kind, sale, account, "can_claim", lock=True, replay=True)
    return once(
        idempotency_key,
        [action, kind, sale, account, reservation, generation],
        lambda: checkout.change(ctx, reservation, generation, action),
        company=ctx.sale.company,
        replay_only=bool(ctx.sale.docstatus),
    )


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def match(
    kind: str, sale: str, account: str, reservation: str, generation: str, idempotency_key: str
) -> dict:
    """Match a held receipt reservation to the checkout draft or move it to approval."""
    return _change("match", kind, sale, account, reservation, generation, idempotency_key)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def renew(
    kind: str, sale: str, account: str, reservation: str, generation: str, idempotency_key: str
) -> dict:
    """Extend the expiry of an active checkout receipt reservation."""
    return _change("renew", kind, sale, account, reservation, generation, idempotency_key)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def release(
    kind: str, sale: str, account: str, reservation: str, generation: str, idempotency_key: str
) -> dict:
    """Release a checkout receipt reservation so another sale can claim it."""
    return _change("release", kind, sale, account, reservation, generation, idempotency_key)


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=120, seconds=60)
def checkout_state(kind: str, sale: str, account: str) -> dict:
    """Return active reservations, latest STK request and total applied amount for the tender."""
    from weft_mpesa.payment_scope import claims

    ctx = scope(kind, sale, account)
    if not is_checkout(ctx.sale):
        raise frappe.PermissionError
    active = claims(ctx.sale)
    # Only expose the aggregate for this permitted native tender, never another account's IDs.
    applied = sum(
        (
            Decimal(r.applied)
            for r in active
            if r.actor == frappe.session.user
            and r.mode == ctx.account.mode_of_payment
            and r.status in ("Matched", "Approved")
        ),
        Decimal(0),
    )
    rows = [
        checkout.summary(r)
        for r in active
        if r.actor == frappe.session.user and r.account == account
    ]
    request = frappe.db.get_value(
        "Weft STK Request",
        {
            "pos_invoice" if kind == "POS Invoice" else "invoice": sale,
            "account": account,
            "company": ctx.sale.company,
        },
        ["name", "status", "receipt_key", "last_check"],
        as_dict=True,
        order_by="creation desc",
    )
    return dict(reservations=rows, request=request, mode_applied=format(applied, ".2f"))
