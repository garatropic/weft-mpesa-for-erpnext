"""Only ERPNext Payment Entry performs ledger writes."""

from decimal import Decimal

import frappe
from frappe.utils import today


def submit(receipt, bill, allocation, dimensions):
    bill.validate_accounts()
    plan = allocation.plan
    entry = frappe.get_doc(
        doctype="Payment Entry",
        payment_type="Receive",
        company=bill.company,
        posting_date=today(),
        mode_of_payment=bill.mode_of_payment,
        party_type="Customer",
        party=allocation.scope.customer,
        paid_from=allocation.scope.account,
        paid_to=bill.collection_account,
        paid_from_account_currency="KES",
        paid_to_account_currency="KES",
        source_exchange_rate=1,
        target_exchange_rate=1,
        paid_amount=receipt.amount_kes,
        received_amount=receipt.amount_kes,
        reference_no=receipt.transaction_id,
        reference_date=today(),
    )
    order = getattr(allocation, "sales_order", None)
    if order:
        previous = Decimal(
            str(frappe.db.get_value("Sales Order", order, "advance_paid", for_update=True) or 0)
        )
    if order and plan.applied:
        entry.append(
            "references",
            dict(
                reference_doctype="Sales Order",
                reference_name=order,
                allocated_amount=float(plan.applied),
            ),
        )
    if plan.invoice:
        request = frappe.db.get_value(
            "Weft STK Request",
            dict(receipt_key=receipt.name, invoice=plan.invoice, company=bill.company),
            "payment_request",
            for_update=True,
        )
        if request:
            pr = frappe.get_doc("Payment Request", request, for_update=True)
            if (
                pr.docstatus != 1
                or pr.company != bill.company
                or pr.reference_name != plan.invoice
                or pr.reference_doctype != "Sales Invoice"
                or pr.party != allocation.scope.customer
                or Decimal(str(pr.outstanding_amount)) < plan.applied
            ):
                frappe.throw(frappe._("Review the changed Payment Request before posting."))
        entry.append(
            "references",
            dict(
                reference_doctype="Sales Invoice",
                reference_name=plan.invoice,
                payment_request=request,
                allocated_amount=float(plan.applied),
            ),
        )
    entry.update(dimensions)
    entry.insert()
    # Native currency fields may round at the configured site precision.
    # Do not submit an entry if either side no longer represents the full receipt.
    if any(
        Decimal(str(value)) != Decimal(receipt.amount_kes)
        for value in (entry.paid_amount, entry.received_amount)
    ):
        frappe.throw(frappe._("Payment Entry precision cannot represent this receipt."))
    entry.submit()
    if order:
        posted = frappe.db.get_value("Sales Order", order, "advance_paid", for_update=True)
        if Decimal(str(posted)) != previous + plan.applied:
            raise frappe.QueryDeadlockError("Order advance changed during posting")
    # ERPNext can read an older payment ledger snapshot inside a racing transaction.
    if plan.invoice:
        outstanding = frappe.db.get_value(
            "Sales Invoice", plan.invoice, "outstanding_amount", for_update=True
        )
        if Decimal(str(outstanding)) != plan.remaining:
            raise frappe.QueryDeadlockError("Invoice balance changed during posting")
    if Decimal(str(entry.unallocated_amount)) != plan.unallocated:
        frappe.throw(frappe._("Payment credit changed during posting."))
    return entry.name
