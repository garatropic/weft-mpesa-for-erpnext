"""An approval authorizes exactly the previewed invoice and credit changes."""

import json
from decimal import Decimal

import frappe

from ..configuration import authorized
from ..policies.finance import balances
from . import accounting
from .common import REALLOC, REFUND, REVERSAL, create, money, parse, require, save


def has_customer_correction(receipt):
    """Read current state under the posting lock even on an older MariaDB snapshot."""
    return bool(
        frappe.db.get_value(
            REALLOC,
            dict(receipt=receipt, correct_customer=["is", "set"], status=["!=", "Declined"]),
            for_update=True,
        )
    )


def clear(ctx, reversal=""):
    require(
        not has_customer_correction(ctx.receipt.name),
        "Check the customer correction before using this receipt.",
    )
    require(
        not frappe.db.get_value(
            REVERSAL,
            dict(
                receipt=ctx.receipt.name,
                verification="Verified",
                name=["!=", reversal],
            ),
            for_update=True,
        ),
        "Review the verified reversal before using this payment.",
    )
    for kind in (REFUND, REVERSAL):
        require(
            not frappe.db.get_value(
                kind, dict(receipt=ctx.receipt.name, conflict=1), for_update=True
            ),
            "Resolve the refund and reversal conflict first.",
        )


def preview(ctx, targets):
    clear(ctx)
    require(
        not frappe.db.get_value(
            REFUND, dict(receipt=ctx.receipt.name, reserved=1), for_update=True
        ),
        "Resolve the refund reservation before changing this allocation.",
    )
    require(isinstance(targets, dict) and len(targets) <= 50, "Check allocation rows.")
    before = accounting.allocations(ctx.entry)
    after = {key: parse(value) for key, value in targets.items()}
    outstanding = {}
    names = sorted(before.keys() | after.keys())
    require(
        len(names) <= 100 and all(isinstance(n, str) and n for n in names), "Check invoice names."
    )
    filters = {"name": ["in", names]}
    visible = (
        frappe.get_list("Sales Invoice", filters=filters, pluck="name", limit_page_length=100)
        if names
        else []
    )
    if set(visible) != set(names):
        raise frappe.PermissionError
    fields = [
        "name",
        "docstatus",
        "company",
        "customer",
        "debit_to",
        "currency",
        "is_return",
        "is_pos",
        "outstanding_amount",
    ]
    if ctx.bill.branch:
        require(frappe.get_meta("Sales Invoice").has_field("branch"), "Check the invoice branch.")
        fields.append("branch")
    invoices = (
        frappe.db.get_values(
            "Sales Invoice",
            filters,
            fields,
            for_update=True,
            as_dict=True,
            order_by="name asc",
            limit=100,
        )
        if names
        else []
    )
    require(len(invoices) == len(names), "Refresh the selected invoices.")
    for invoice in invoices:
        require(
            invoice.docstatus == 1
            and invoice.company == ctx.bill.company
            and invoice.customer == ctx.entry.party
            and invoice.debit_to == ctx.entry.paid_from
            and invoice.currency == "KES"
            and not invoice.is_return
            and not invoice.is_pos
            and (not ctx.bill.branch or invoice.get("branch") == ctx.bill.branch),
            "Choose a submitted invoice for this customer and company. Use a separate correction for another customer.",
        )
        outstanding[invoice.name] = money(invoice.outstanding_amount)
    credit = money(ctx.entry.unallocated_amount)
    try:
        expected, remaining = balances(before, after, outstanding, credit)
    except ValueError as error:
        frappe.throw(str(error))
    lines = [
        f"{name}: allocated {before.get(name, 0)} → {after.get(name, 0)}, outstanding {balance} → {expected[name]}"
        for name, balance in outstanding.items()
    ]
    lines.append(f"Customer credit: {credit} → {remaining} KES")
    return "\n".join(lines)


def propose(ctx, targets, reason):
    comparison = preview(ctx, targets)
    require(
        not frappe.db.get_value(
            REALLOC, dict(receipt=ctx.receipt.name, status="Awaiting approval"), for_update=True
        ),
        "Review the existing proposal first.",
    )
    return create(
        ctx,
        "reallocation",
        reason,
        proposal_json=json.dumps(targets),
        comparison=comparison,
        amount_kes=ctx.receipt.amount_kes,
    )


def apply(ctx, doc):
    if doc.correct_customer:
        authorized("Customer", doc.correct_customer)
        save(doc, "Awaiting native correction", status="Awaiting correction")
        return
    targets = json.loads(doc.proposal_json)
    require(
        preview(ctx, targets) == doc.comparison,
        "Balances changed. Decline this request and preview the new allocation.",
    )
    links = accounting.reallocate(
        ctx.entry, {key: Decimal(value) for key, value in targets.items()}
    )
    save(
        doc,
        "Applied",
        status="Completed",
        outcome=ctx.entry.name,
        unreconciliations=", ".join(links),
    )


def correction(ctx, customer, reason):
    clear(ctx)
    require(
        customer != ctx.entry.party and not authorized("Customer", customer).disabled,
        "Choose a different active customer.",
    )
    require(
        not frappe.db.get_value(REFUND, dict(receipt=ctx.receipt.name, reserved=1), for_update=True)
        and not frappe.db.get_value(
            REALLOC, dict(receipt=ctx.receipt.name, status="Awaiting approval"), for_update=True
        ),
        "Review pending refunds and allocations before changing customer.",
    )
    return create(
        ctx,
        "reallocation",
        reason,
        correct_customer=customer,
        amount_kes=ctx.receipt.amount_kes,
        comparison=f"Customer correction: {ctx.entry.party} → {customer}. Review the two accounts separately.",
    )


def link(ctx, doc, journal, reason):
    require(
        doc.status == "Awaiting correction" and doc.correct_customer and reason.strip(),
        "Review the approved correction and both customer balances.",
    )
    authorized("Customer", doc.correct_customer)
    correction = authorized("Journal Entry", journal, lock=True)
    amount = money(doc.amount_kes)
    movements = {
        (r.party, money(r.debit), money(r.credit))
        for r in correction.accounts
        if r.party_type == "Customer" and r.account_currency == "KES"
    }
    require(
        correction.company == ctx.bill.company
        and correction.docstatus == 1
        and correction.posting_date >= ctx.entry.posting_date
        and len(correction.accounts) == 2
        and movements == {(ctx.entry.party, amount, 0), (doc.correct_customer, 0, amount)}
        and not frappe.db.get_value(REALLOC, dict(correction=journal), for_update=True),
        "Link a submitted correction for both customers in this company.",
    )
    save(doc, "Linked customer correction", correction=journal, detail=reason, status="Completed")
