"""Reserve immutable, company-scoped aliases without modifying native document names."""

import secrets
import string

import frappe
from frappe import _
from frappe.model.document import Document

from weft_mpesa.configuration import authorized
from weft_mpesa.policies.references import (
    CUSTOMER_PREFIX,
    INVOICE_PREFIX,
    STK_PREFIX,
    fits_prompt,
    invoice_reference,
)

REFERENCE = "Weft Payment Reference"


def alias(prefix):
    return prefix + "".join(
        secrets.choice(string.ascii_uppercase + string.digits) for _ in range(9)
    )


class WeftPaymentReference(Document):
    def validate(self):
        if not self.is_new():
            frappe.throw(_("Payment references are permanent."))
        authorized("Company", self.company)
        authorized("Customer", self.customer)
        if self.invoice:
            doc = authorized("Sales Invoice", self.invoice)
            if (doc.company, doc.customer) != (self.company, self.customer):
                frappe.throw(_("Invoice does not match company and customer."))
            self.target_key = "I:" + self.invoice
            self.payment_reference = (
                self.invoice if invoice_reference(self.invoice) else alias(INVOICE_PREFIX)
            )
        else:
            self.target_key = "C:" + self.customer
            self.payment_reference = alias(CUSTOMER_PREFIX)

        self.stk_reference = (
            self.payment_reference if fits_prompt(self.payment_reference) else alias(STK_PREFIX)
        )

    def on_trash(self):
        frappe.throw(_("Payment references cannot be reused."))


def on_doctype_update():
    frappe.db.add_unique(REFERENCE, ["company", "payment_reference"])
    frappe.db.add_unique(REFERENCE, ["company", "target_key"])
    frappe.db.add_unique(REFERENCE, ["company", "stk_reference"])
