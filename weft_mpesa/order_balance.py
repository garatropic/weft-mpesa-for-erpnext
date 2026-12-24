"""Resolve a submitted order under its row lock. Reject ambiguous invoice totals."""

from decimal import Decimal

import frappe
from frappe import _

from .configuration import authorized
from .payment_replay import digest
from .policies.advances import Balance, eligible_order

ORDER = "Sales Order"
REQUEST = "Weft STK Request"


def eligible(order):
    return (
        eligible_order(
            order.docstatus == 1,
            order.currency,
            bool(order.get("is_return")),
            order.status,
            Decimal(str(order.per_billed)),
        )
        and not authorized("Customer", order.customer).disabled
    )


def snapshot(order):
    # Another reserved deposit posting changes advance_paid, not the terms of the order.
    return digest(
        order.company,
        order.customer,
        order.get("branch"),
        order.status,
        order.per_billed,
        order.grand_total,
        order.rounded_total,
        [(r.name, r.item_code, r.qty, r.amount, r.billed_amt) for r in order.items],
    )


def _unbilled(order, lock):
    total = Decimal(str(order.rounded_total or order.grand_total))
    if not order.per_billed and not any(row.billed_amt for row in order.items):
        return total
    parents = frappe.db.get_values(
        "Sales Invoice Item",
        dict(sales_order=order.name, docstatus=1),
        "parent",
        limit=501,
        for_update=lock,
    )
    names = sorted({row[0] for row in parents})
    if not names or len(parents) > 500:
        return None
    # Never prorate mixed orders or infer money from rounded per_billed percentages.
    items = frappe.db.get_values(
        "Sales Invoice Item",
        dict(parent=["in", names], docstatus=1),
        "sales_order",
        limit=501,
        for_update=lock,
    )
    if len(items) != len(parents) or any(row[0] != order.name for row in items):
        return None
    rows = frappe.db.get_values(
        "Sales Invoice",
        dict(
            name=["in", names],
            docstatus=1,
            company=order.company,
            customer=order.customer,
            currency="KES",
            is_return=0,
        ),
        ["grand_total", "rounded_total"],
        as_dict=True,
        limit=501,
        for_update=lock,
    )
    if len(rows) != len(names):
        return None
    return max(
        Decimal(0), total - sum(Decimal(str(row.rounded_total or row.grand_total)) for row in rows)
    )


def capacity(order, *, lock=True, posting_receipt=None):
    """Collection reserves every receipt. Posting honors earlier requests first."""
    if not eligible(order):
        return None
    unbilled = _unbilled(order, lock)
    if unbilled is None:
        return None
    rows = frappe.db.get_values(
        REQUEST,
        dict(company=order.company, sales_order=order.name, status="Verified"),
        ["receipt_key", "amount_kes"],
        order_by="creation asc, name asc",
        as_dict=True,
        limit=501,
        for_update=lock,
    )
    if len(rows) > 500 or any(not r.receipt_key for r in rows):
        return None
    if posting_receipt:
        positions = [i for i, row in enumerate(rows) if row.receipt_key == posting_receipt]
        if len(positions) != 1:
            return None
        rows = rows[: positions[0]]
    held = sum((Decimal(r.amount_kes) for r in rows), Decimal(0))
    return Balance(unbilled, Decimal(str(order.advance_paid or 0)), held)


def remaining(order, lock=True):
    balance = capacity(order, lock=lock)
    if not balance:
        frappe.throw(_("Check order status, billing and existing advances before collecting."))
    return balance.available
