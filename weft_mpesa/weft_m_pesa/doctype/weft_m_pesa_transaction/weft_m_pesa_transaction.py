import frappe

from weft_mpesa.receipt_records import ProtectedRecord


class WeftMPesaTransaction(ProtectedRecord):
    pass


def on_doctype_update():
    frappe.db.add_unique("Weft M-Pesa Transaction", ["environment", "shortcode", "transaction_id"])
    frappe.db.add_index("Weft M-Pesa Transaction", ["company", "first_seen"])
    frappe.db.add_index("Weft M-Pesa Transaction", ["paybill", "environment", "first_seen"])
    frappe.db.add_index("Weft M-Pesa Transaction", ["paybill", "environment", "provider_day"])
