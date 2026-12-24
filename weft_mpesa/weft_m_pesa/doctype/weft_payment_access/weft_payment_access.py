import frappe
from frappe import _
from frappe.model.document import Document

from weft_mpesa.configuration import BILL, authorized


class WeftPaymentAccess(Document):
    def validate(self):
        if (
            not self.actor
            or not self.company
            or not self.account
            or self.identity_type not in ("Individual", "Integration")
        ):
            frappe.throw(_("Select the user, company, account and identity type."))
        authorized("Company", self.company)
        authorized("User", self.actor, lock=True)
        bill = authorized(BILL, self.account)
        if bill.company != self.company or (bill.branch and bill.branch != self.branch):
            raise frappe.PermissionError
        if (self.read_daily or self.submit_daily) and (
            self.identity_type != "Integration" or (self.submit_daily and not self.read_daily)
        ):
            frappe.throw(_("Daily access requires an integration with read access."))
        if (self.can_finance or self.read_daily) and (
            self.profile or (bill.branch or "") != (self.branch or "")
        ):
            frappe.throw(
                _("For finance requests, match the account branch and leave POS Profile empty.")
            )
        if self.profile:
            profile = authorized("POS Profile", self.profile)
            if profile.company != self.company or bill.mode_of_payment not in {
                p.mode_of_payment for p in profile.payments
            }:
                frappe.throw(_("Map the collection mode to the POS profile first."))
        if self.identity_type == "Integration" and self.can_approve:
            frappe.throw(_("Only individual users can approve."))
        if not 1 <= self.lookback_minutes <= 1440 or (self.can_claim and not self.profile):
            frappe.throw(_("Check the lookback window and POS profile."))
        if frappe.db.exists(
            self.doctype,
            dict(
                actor=self.actor,
                identity_type=["!=", self.identity_type],
                name=["!=", self.name or ""],
            ),
        ):
            frappe.throw(_("Use a separate identity for integrations."))


def on_doctype_update():
    frappe.db.add_unique("Weft Payment Access", ["actor", "account", "profile"])
