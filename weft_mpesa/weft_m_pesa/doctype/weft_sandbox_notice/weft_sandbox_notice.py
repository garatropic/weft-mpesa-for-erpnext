import frappe
from frappe import _
from frappe.model.document import Document


class WeftSandboxNotice(Document):
    """Restricted, unverified observations. Never consumed as accounting evidence."""

    def validate(self):
        if not self.is_new():
            frappe.throw(_("Sandbox notices cannot be edited."))

    def on_trash(self):
        frappe.throw(_("Sandbox notices cannot be deleted individually."))
