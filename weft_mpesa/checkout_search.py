"""Only expose a masked view of available, unallocated funds in an authorized account."""

from datetime import timedelta
from decimal import Decimal

import frappe
from frappe.utils import now_datetime

from .controls import CLAIM
from .payment_scope import remaining
from .receipts import RECEIPT
from .transactions import REGISTER, from_verified


def _allowed(ctx, rows, *, lock=False, reserved=False):
    """Batch the same evidence and allocation checks for a page or a locked claim."""
    if not rows:
        return set()
    names = [row.name for row in rows]
    codes = [row.transaction_id for row in rows]
    keys = [from_verified(row).name for row in rows]

    def read(kind, filters, fields):
        return frappe.db.get_values(
            kind,
            filters,
            fields,
            as_dict=True,
            for_update=lock,
            limit=len(names) + 1,
            order_by="name asc",
        )

    latest = read(
        REGISTER,
        dict(
            name=["in", keys], status="Verified", company=ctx.sale.company, paybill=ctx.account.name
        ),
        ["name", "receipt", "sources"],
    )
    verified = {r.name: r for r in latest}
    taken = set()
    if not reserved:
        taken = {
            r.name
            for r in read(
                CLAIM,
                dict(name=["in", names], status=["not in", ["Released", "Declined"]]),
                ["name"],
            )
        }
    taken.update(
        r.name
        for r in read(
            "Weft Posting",
            dict(name=["in", names]),
            ["name", "entry", "proposed_invoice", "candidate_entry"],
        )
        if r.entry or r.proposed_invoice or r.candidate_entry
    )
    entries = read(
        "Payment Entry",
        dict(company=ctx.sale.company, reference_no=["in", codes], docstatus=["!=", 2]),
        ["reference_no"],
    )
    requests = read(
        "Weft STK Request",
        dict(receipt_key=["in", names]),
        ["receipt_key", "status", "account", "invoice", "pos_invoice"],
    )
    if len(entries) > len(names) or len(requests) > len(names):
        return set()
    posted = {entry.reference_no.upper() for entry in entries}
    by_receipt = {}
    for req in requests:
        by_receipt.setdefault(req.receipt_key, []).append(req)
    result = set()
    for row, key in zip(rows, keys, strict=True):
        if row.name in taken or row.transaction_id.upper() in posted:
            continue
        if (row.company, row.paybill, row.environment, row.shortcode) != (
            ctx.sale.company,
            ctx.account.name,
            ctx.account.environment,
            ctx.account.shortcode,
        ):
            continue
        tx = verified.get(key)
        if not tx or tx.receipt != row.name:
            continue
        matches = by_receipt.get(row.name, [])
        if matches or "STK" in tx.sources:
            field = "pos_invoice" if ctx.sale.doctype == "POS Invoice" else "invoice"
            if (
                len(matches) != 1
                or matches[0].status != "Verified"
                or matches[0].account != row.paybill
                or matches[0].get(field) != ctx.sale.name
            ):
                continue
        elif row.payment_reference:
            continue
        result.add(row.name)
    return result


def eligible(ctx, row, *, reserved=False):
    return row.name in _allowed(ctx, [row], lock=True, reserved=reserved)


def candidates(ctx, code="", start=0, limit=20):
    filters = dict(
        company=ctx.sale.company,
        paybill=ctx.account.name,
        creation=[">=", now_datetime() - timedelta(minutes=ctx.grant.lookback_minutes)],
    )
    if code:
        filters["transaction_id"] = code
    rows = frappe.get_all(
        RECEIPT,
        filters=filters,
        fields=[
            "name",
            "company",
            "paybill",
            "shortcode",
            "environment",
            "transaction_id",
            "payment_reference",
            "amount_kes",
            "creation",
        ],
        order_by="creation desc, name asc",
        limit_start=start,
        limit_page_length=limit,
    )
    allowed = _allowed(ctx, rows)
    return [r for r in rows if r.name in allowed]


def search(ctx, code, start, limit):
    if not 0 <= start <= 1000 or not 1 <= limit <= 50:
        raise frappe.ValidationError
    rows = candidates(ctx, code, start, limit)
    due = remaining(ctx.sale, lock=False)
    return [
        dict(receipt=r.name, amount=r.amount_kes, time=str(r.creation), status="Verified")
        for r in sorted(rows, key=lambda row: Decimal(row.amount_kes) != due)
    ]


def suffix_count(ctx, suffix):
    # Ambiguity across the entire account requires full confirmation, even across pages.
    filters = dict(
        company=ctx.sale.company,
        paybill=ctx.account.name,
        creation=[">=", now_datetime() - timedelta(minutes=ctx.grant.lookback_minutes)],
        transaction_id=["like", "%" + suffix],
    )
    return len(frappe.get_all(RECEIPT, filters=filters, pluck="name", limit_page_length=2))
