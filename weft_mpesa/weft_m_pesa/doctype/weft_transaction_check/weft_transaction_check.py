import frappe

from weft_mpesa.receipt_records import ProtectedRecord


class WeftTransactionCheck(ProtectedRecord):
    pass


def on_doctype_update():
    frappe.db.add_index("Weft Transaction Check", ["paybill", "transaction_id", "creation"])
