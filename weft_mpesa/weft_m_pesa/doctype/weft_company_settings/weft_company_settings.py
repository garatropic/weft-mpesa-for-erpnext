import frappe
from frappe import _

from weft_mpesa import activation_config, settings_review
from weft_mpesa.configuration import (
    BILL,
    COMPANY,
    ApprovedSettings,
    authorized,
    effective,
)
from weft_mpesa.environment import selected
from weft_mpesa.finance.common import validate_templates


class WeftCompanySettings(ApprovedSettings):
    def onload(self):
        self.check_permission("read")
        authorized("Company", self.company)
        settings_review.describe(self, self)

    def validate(self):
        self.validate_approval()
        old = self.get_doc_before_save()
        if (self.posting_template or "") != ((old.posting_template if old else None) or ""):
            raise frappe.PermissionError
        if self.environment == "Production" and not self.paused and selected() != "Production":
            frappe.throw(_("Production collections are unavailable. Keep new requests paused."))
        if (
            not 1 <= int(self.reservation_minutes or 0) <= 120
            or not 1 <= int(self.posting_retries or 0) <= 10
        ):
            frappe.throw(_("Choose a reservation timeout of 1–120 minutes and 1–10 retries."))
        effective(self)
        validate_templates(self, old)
        if self.default_paybill:
            bill = authorized(BILL, self.default_paybill)
            if (bill.company, bill.environment) != (self.company, self.environment):
                frappe.throw(
                    _("Default M-Pesa account must belong to this company and environment.")
                )
        # User-filtered lists can hide incompatible overrides on other branches.
        # Read only the two interacting fields after authorizing the parent.
        if not self.is_new():
            self.check_permission("write")
            self.validate_overrides()
        settings_review.stage(self, self.get_doc_before_save() or self)
        activation_config.protect_company(self, old)
        self.describe_policy(effective(self))

    def validate_overrides(self):
        # A concurrent M-Pesa account save may have committed after this transaction's
        # first consistent read. Check current rows under the same write lock.
        rows = frappe.db.get_values(
            BILL,
            filters={"company": self.company, "environment": self.environment},
            fieldname=["validation_mode", "timeout_action"],
            for_update=True,
            as_dict=True,
            order_by=None,
            distinct=True,
        )
        for row in rows:
            effective(self, row)


def on_doctype_update():
    frappe.db.add_unique(COMPANY, ["company", "environment"])
