from weft_mpesa.receipt_records import ProtectedRecord


class WeftPosting(ProtectedRecord):
    def before_insert(self):
        import frappe

        super().before_insert()
        self.finance_account = frappe.db.get_value("Weft Verified Receipt", self.receipt, "paybill")


def on_doctype_update():
    import frappe

    # Empty links must not compete for the unique claim. Stop on legacy duplicates.
    posting = frappe.qb.DocType("Weft Posting")
    frappe.qb.update(posting).set(posting.entry, None).where(posting.entry == "").run()
    frappe.db.add_unique("Weft Posting", ["entry"])
