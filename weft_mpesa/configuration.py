"""Shared authorization and approval boundary for native Desk configuration."""

import frappe
from frappe import _
from frappe.model.document import Document

from weft_mpesa.policies.settings import DEFAULTS, resolve

COMPANY = "Weft Company Settings"
BILL = "Weft M-Pesa Account"


def authorized(doctype: str, name: str, *, lock: bool = False) -> Document:
    doc = frappe.get_doc(doctype, name, for_update=lock)
    doc.check_permission("read")
    return doc


def settings_for(company: str, environment: str, *, lock: bool = False) -> Document:
    key = frappe.db.get_value(
        COMPANY, dict(company=company, environment=environment), for_update=lock
    )
    if not key:
        frappe.throw(_("Save company settings for this environment first."))
    return authorized(COMPANY, key, lock=lock)


def policy_values(doc):
    return {key: doc.get(key) for key in (*DEFAULTS, "fifo_order")}


def effective(settings, bill=None):
    try:
        overrides = policy_values(bill) if bill else {}
        overrides.pop("approval_policy", None)
        return resolve(policy_values(settings), overrides)
    except ValueError as error:
        frappe.throw(_("Invalid payment policy: {0}").format(str(error)))


class ApprovedSettings(Document):
    def validate_approval(self):
        """Authorize ordinary saves independently of sensitive change review."""
        if "Accounts Manager" not in frappe.get_roles() and frappe.session.user != "Administrator":
            frappe.throw(
                _("Only an Accounts Manager can approve M-Pesa settings."),
                frappe.PermissionError,
            )
        company = authorized("Company", self.company)
        if company.default_currency != "KES":
            frappe.throw(_("Select a company using KES."))
        old = self.get_doc_before_save()
        if old and any(
            old.get(key) != self.get(key) for key in ("company", "environment", "shortcode")
        ):
            frappe.throw(_("Company, environment and shortcode cannot be reassigned."))
        self.flags.ignore_version = False
        self.revision = (old.revision if old else 0) + 1

    def describe_policy(self, policy):
        meta = frappe.get_meta(COMPANY)
        self.effective_policy = "\n".join(
            f"{meta.get_field(key).label}: {value}" for key, value in policy.items()
        )
