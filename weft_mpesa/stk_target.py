"""Resolve the sale-specific balance and reference before reserving a prompt."""

import frappe

from .configuration import authorized
from .order_balance import ORDER
from .payment_scope import is_checkout, remaining


def balance(doc, *, request=None):
    if (
        doc.doctype != ORDER
        and not is_checkout(doc)
        and (doc.doctype != "Sales Invoice" or doc.docstatus != 1 or doc.outstanding_amount <= 0)
    ):
        raise frappe.PermissionError
    return remaining(doc, request=request)


def reference(doc, *, external):
    if is_checkout(doc) or doc.doctype == ORDER:
        return "WST" + frappe.generate_hash(length=9).upper()
    if external:
        from .weft_m_pesa.doctype.weft_payment_reference.weft_payment_reference import alias

        return frappe.db.get_value(
            "Weft Payment Reference", dict(company=doc.company, invoice=doc.name), "stk_reference"
        ) or alias("WST")
    return _reference(doc)


def _reference(doc):
    kind = "Weft Payment Reference"
    key = frappe.db.get_value(kind, {"company": doc.company, "invoice": doc.name})
    if key:
        return authorized(kind, key).stk_reference
    return (
        frappe.get_doc(doctype=kind, company=doc.company, customer=doc.customer, invoice=doc.name)
        .insert()
        .stk_reference
    )
