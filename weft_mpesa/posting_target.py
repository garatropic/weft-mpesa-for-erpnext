"""Lock the authorized invoice snapshot and resolve the exact original reference."""

from dataclasses import dataclass
from decimal import Decimal
from html import unescape

import frappe
from erpnext.accounts.party import get_party_account

from .configuration import authorized
from .policies.allocation import Invoice, Plan, Scope, allocate
from .policies.references import CUSTOMER_PREFIX, valid_reference


@dataclass(frozen=True)
class Allocation:
    scope: Scope
    plan: Plan


def _target(bill, reference):
    if not reference:
        return None
    matches = {}
    for field in ("payment_reference", "stk_reference"):
        key = frappe.db.get_value(
            "Weft Payment Reference", {"company": bill.company, field: reference}
        )
        if key:
            alias = authorized("Weft Payment Reference", key)
            if alias.get(field) == reference:
                matches[key] = (alias.customer, alias.invoice or None)
    if len(matches) == 1:
        return next(iter(matches.values()))
    if (
        matches
        or reference.upper().startswith((CUSTOMER_PREFIX, "WIV", "WST"))
        or not valid_reference(reference, 20)
    ):
        return None
    row = frappe.db.get_value(
        "Sales Invoice",
        dict(company=bill.company, name=reference),
        ["name", "customer"],
        as_dict=True,
    )
    if row and row.name == reference:
        return row.customer, row.name
    return None


def proposal(receipt, bill, policy, invoice=None):
    target = (
        (invoice.customer, invoice.name)
        if invoice
        else _target(bill, unescape(receipt.payment_reference or ""))
    )
    if not target:
        return None
    customer, explicit = target
    if authorized("Customer", customer, lock=True).disabled or (not explicit and bill.branch):
        return None
    account = get_party_account("Customer", customer, bill.company)
    scope = Scope(bill.company, customer, account)
    filters = dict(
        company=bill.company,
        customer=customer,
        docstatus=1,
        is_return=0,
        is_pos=0,
        currency="KES",
        debit_to=account,
        outstanding_amount=[">", 0],
    )
    if explicit:
        filters["name"] = explicit
    if bill.branch:
        if not frappe.get_meta("Sales Invoice").has_field("branch"):
            return None
        filters["branch"] = bill.branch
    rows = []
    if explicit or policy["customer_accounts"] == "FIFO":
        # Do not auto-allocate when permission filtering hides another eligible invoice.
        rows = frappe.db.get_values(
            "Sales Invoice",
            filters,
            ["name", "outstanding_amount", "posting_date", "due_date"],
            as_dict=True,
            for_update=True,
            order_by="name asc",
            limit=101,
        )
        if len(rows) > 100:
            return None
        visible = (
            set(
                frappe.get_list(
                    "Sales Invoice",
                    filters={"name": ["in", [r.name for r in rows]]},
                    pluck="name",
                    limit_page_length=101,
                )
            )
            if rows
            else set()
        )
        if len(rows) != len(visible):
            raise frappe.PermissionError
    invoices = [
        Invoice(r.name, scope, Decimal(str(r.outstanding_amount)), r.posting_date, r.due_date)
        for r in rows
    ]
    # Compute the proposed split independently of the approval gate.
    plan = allocate(
        Decimal(receipt.amount_kes),
        scope,
        invoices,
        {**policy, "posting": "After verification"},
        explicit_invoice=explicit,
    )
    if plan.review and plan.review != "Choose invoices":
        return None
    return Allocation(scope, plan)
