from weft_mpesa.receipt_records import ProtectedRecord


class WeftStatementActivity(ProtectedRecord):
    pass


def on_doctype_update():
    import frappe

    frappe.db.add_index("Weft Statement Activity", ["paybill", "environment", "day", "kind"])
