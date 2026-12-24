"""Append-only evidence and processing history, created only by the receipt service."""

import frappe
from frappe import _
from frappe.model.document import Document

_WRITER = object()


class ProtectedRecord(Document):
    def before_insert(self):
        if self.flags.get("receipt_writer") is not _WRITER:
            self.deny_change()

    def validate(self):
        if not self.is_new():
            self.deny_change()

    def deny_change(self, *args, **kwargs):
        frappe.throw(_("Payment history cannot be changed."), frappe.PermissionError)

    before_cancel = deny_change
    on_trash = deny_change
    before_rename = deny_change


def append_record(doctype, name, **fields):
    doc = frappe.get_doc(doctype=doctype, **fields)
    doc.flags.receipt_writer = _WRITER
    doc.insert(set_name=name, ignore_permissions=True, ignore_if_duplicate=True)
