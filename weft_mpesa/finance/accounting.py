"""Native KES customer ledger operations. The caller owns the transaction and locks."""

from decimal import Decimal

import frappe
from erpnext.accounts.doctype.payment_entry.payment_entry import get_outstanding_reference_documents
from frappe.utils import today

from ..configuration import authorized

PE = "Payment Entry"
SI = "Sales Invoice"


def money(value):
    """Convert a numeric or string ledger value to an exact Decimal."""
    return Decimal(str(value or 0))


def credit(entry, credit_note=None):
    """Return available unallocated KES credit on a Payment Entry or submitted credit note."""
    if not credit_note:
        return money(entry.unallocated_amount)
    kind, name = SI, credit_note
    rows = (
        get_outstanding_reference_documents(
            dict(
                company=entry.company,
                party_type="Customer",
                party=entry.party,
                party_account=entry.paid_from,
                payment_type="Pay",
                posting_date=today(),
                voucher_type=kind,
                voucher_no=name,
                get_outstanding_invoices=True,
            )
        )
        or []
    )
    return -sum(
        (
            money(r["outstanding_amount"])
            for r in rows
            if r["voucher_type"] == kind and r["voucher_no"] == name
        ),
        Decimal(0),
    )


def reconciliation(entry):
    rec = frappe.new_doc("Payment Reconciliation")
    rec.check_permission("read")
    rec.update(
        dict(
            company=entry.company,
            party_type="Customer",
            party=entry.party,
            receivable_payable_account=entry.paid_from,
            payment_limit=100,
            invoice_limit=100,
        )
    )
    return rec


def pay(entry, bill, amount, code, date, credit_note=None, funding=None):
    """Create and submit a native outgoing Payment Entry to settle a verified refund or reversal."""
    bill.validate_accounts()
    available = credit(entry, credit_note)
    if not 0 < amount <= available:
        frappe.throw(frappe._("Customer credit changed. Review the payment."))
    doc = frappe.get_doc(
        doctype=PE,
        company=entry.company,
        payment_type="Pay",
        party_type="Customer",
        party=entry.party,
        paid_from=funding or bill.collection_account,
        paid_to=entry.paid_from,
        paid_from_account_currency="KES",
        paid_to_account_currency="KES",
        source_exchange_rate=1,
        target_exchange_rate=1,
        paid_amount=float(amount),
        received_amount=float(amount),
        mode_of_payment=bill.mode_of_payment,
        posting_date=date,
        reference_date=date,
        reference_no=code,
    )
    if credit_note:
        doc.append(
            "references",
            dict(
                reference_doctype=SI,
                reference_name=credit_note,
                outstanding_amount=-float(available),
                allocated_amount=-float(amount),
            ),
        )
    doc.insert()
    if (
        doc.paid_from != (funding or bill.collection_account)
        or doc.paid_to != entry.paid_from
        or money(doc.paid_amount) != amount
        or money(doc.received_amount) != amount
    ):
        frappe.throw(frappe._("Check refund accounts and KES precision before posting."))
    doc.submit()
    if not credit_note:
        rec = reconciliation(entry)
        rec.append(
            "invoices",
            dict(
                invoice_type=PE,
                invoice_number=doc.name,
                outstanding_amount=float(amount),
                currency="KES",
            ),
        )
        rec.append(
            "allocation",
            dict(
                reference_type=PE,
                reference_name=entry.name,
                invoice_type=PE,
                invoice_number=doc.name,
                amount=float(available),
                unreconciled_amount=float(available),
                allocated_amount=float(amount),
                currency="KES",
                exchange_rate=1,
            ),
        )
        rec.reconcile()
        entry.reload()
    if money(doc.paid_amount) != amount or credit(entry, credit_note) != available - amount:
        frappe.throw(frappe._("Could not confirm the credit after payment."))
    return doc.name


def allocations(entry):
    """Extract current Sales Invoice allocations from a submitted Payment Entry."""
    result = {}
    for row in entry.references:
        if row.reference_doctype == PE and row.allocated_amount > 0:
            continue  # Already reconciled outgoing payment. Never free this credit.
        if row.reference_doctype != SI or row.allocated_amount < 0 or row.payment_term:
            frappe.throw(frappe._("Review this payment schedule in ERPNext."))
        result[row.reference_name] = result.get(row.reference_name, Decimal(0)) + money(
            row.allocated_amount
        )
    return result


def reallocate(entry, targets):
    """Unreconcile changed invoices and apply approved target allocations via native ERPNext tools."""
    entry.check_permission("write")
    previous = allocations(entry)
    changed = {
        key for key in previous.keys() | targets.keys() if previous.get(key) != targets.get(key)
    }
    invoices = {name: authorized(SI, name, lock=True) for name in sorted(changed)}
    expected = {
        name: money(inv.outstanding_amount) + previous.get(name, 0) - targets.get(name, 0)
        for name, inv in invoices.items()
    }
    links = []
    if changed.intersection(previous):
        undo = frappe.new_doc("Unreconcile Payment")
        undo.update(dict(company=entry.company, voucher_type=PE, voucher_no=entry.name))
        undo.add_references()
        undo.allocations = [
            row
            for row in undo.allocations
            if row.reference_doctype == SI and row.reference_name in changed
        ]
        undo.save().submit()
        links.append(undo.name)
    entry.reload()
    remaining = money(entry.unallocated_amount)
    if changed.intersection(targets):
        rec = reconciliation(entry)
        for name in sorted(changed.intersection(targets)):
            inv = invoices[name].reload()
            rec.append(
                "invoices",
                dict(
                    invoice_type=SI,
                    invoice_number=name,
                    outstanding_amount=inv.outstanding_amount,
                    currency="KES",
                ),
            )
            rec.append(
                "allocation",
                dict(
                    reference_type=PE,
                    reference_name=entry.name,
                    invoice_type=SI,
                    invoice_number=name,
                    amount=float(remaining),
                    unreconciled_amount=entry.unallocated_amount,
                    allocated_amount=float(targets[name]),
                    currency="KES",
                    exchange_rate=1,
                ),
            )
            remaining -= targets[name]
        rec.reconcile()
    if allocations(entry.reload()) != targets or any(
        money(inv.reload().outstanding_amount) != expected[name] for name, inv in invoices.items()
    ):
        frappe.throw(frappe._("Reconciliation did not produce the approved balances."))
    return links
