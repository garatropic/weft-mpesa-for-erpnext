import re

import frappe
from frappe import _

from weft_mpesa import activation, activation_config, reconciliation, settings_review, status_checks
from weft_mpesa.configuration import (
    BILL,
    ApprovedSettings,
    authorized,
    effective,
    settings_for,
)
from weft_mpesa.daraja.callback_urls import public_origin
from weft_mpesa.environment import provisioned
from weft_mpesa.paybill_setup import destinations, isolated, registration_state


class WeftMPesaAccount(ApprovedSettings):
    def onload(self):
        # Company defaults may have changed since the last M-Pesa account revision.
        self.check_permission("read")
        authorized("Company", self.company)
        settings = settings_for(self.company, self.environment)
        from weft_mpesa.controls import blocked, modes

        self.set_onload(
            "approval_conflicts",
            dict(
                revision=settings.revision,
                rules={k: v for k, v in modes(settings).items() if blocked(settings, self, k)},
            ),
        )
        settings_review.describe(self, settings)
        policy = effective(settings, self)
        self.describe_policy(policy)
        self.set_onload("sync", reconciliation.summary(self, settings))
        self.set_onload("offline", bool(isolated()))
        self.set_onload("provisioned", provisioned(self))
        self.set_onload("status_unavailable", status_checks.unavailable(self))
        urls = destinations(self)
        self.set_onload("activation", activation.summary(self, settings))
        self.set_onload("callback_urls", urls)
        self.set_onload("registration", registration_state(self, settings, policy, urls))

    def validate(self):
        self.validate_approval()
        old = self.get_doc_before_save()
        for field in (
            "approval_policy",
            "legacy_decision",
            "registration_target",
            "registration_status",
            "registration_code",
            "registration_time",
        ):
            self.set(field, old.get(field) if old else None)
        if self.callback_base_url and not public_origin(self.callback_base_url):
            frappe.throw(_("Enter a public HTTPS origin without a path, port or query."))
        if not isinstance(self.shortcode, str) or not re.fullmatch("[0-9]{5,7}", self.shortcode):
            frappe.throw(_("Enter the numeric shortcode supplied by Safaricom."))
        if self.account_type not in ("Paybill", "Till") or (
            old and (old.account_type or "Paybill") != self.account_type
        ):
            frappe.throw(
                _("Choose Paybill or Till when creating an account. Account type cannot change.")
            )
        if self.stk_shortcode and (
            self.account_type != "Till" or not re.fullmatch("[0-9]{5,7}", self.stk_shortcode)
        ):
            frappe.throw(
                _("Only Till accounts can specify a separate numeric STK business shortcode.")
            )
        if self.account_type == "Till" and self.passkey and not self.stk_shortcode:
            frappe.throw(_("Enter the STK business shortcode issued with this Till passkey."))
        settings = settings_for(self.company, self.environment, lock=True)
        effective(settings, self)
        from weft_mpesa.finance.daily.ledger import validate_defaults

        validate_defaults(self)
        self.validate_accounts()
        self.validate_sharing()
        if self.branch:
            authorized("Branch", self.branch)
        settings_review.stage(self, settings)
        activation_config.protect(self, old)
        self.describe_policy(effective(settings, self))

    def validate_accounts(self):
        account = authorized("Account", self.collection_account)
        if (
            account.company != self.company
            or account.disabled
            or account.is_group
            or account.account_currency != "KES"
            or account.account_type not in ("Cash", "Bank")
            or account.root_type != "Asset"
        ):
            frappe.throw(_("Select an active KES bank or cash account belonging to this company."))
        # ERPNext adds rows for other companies to shared payment modes. Check
        # parent visibility through the permission-aware list, then read only
        # the authorized company's mapping. Never load other companies' rows.
        visible = frappe.get_list(
            "Mode of Payment",
            filters={"name": self.mode_of_payment, "enabled": 1},
            pluck="name",
            limit_page_length=1,
        )
        if not visible or not frappe.db.get_value(
            "Mode of Payment Account",
            dict(
                parent=visible[0],
                parenttype="Mode of Payment",
                parentfield="accounts",
                company=account.company,
                default_account=account.name,
            ),
            "name",
        ):
            frappe.throw(
                _("Map the Mode of Payment to the selected company and collection account.")
            )
        if self.suspense_account:
            suspense = authorized("Account", self.suspense_account)
            if (
                suspense.company != self.company
                or suspense.is_group
                or suspense.disabled
                or suspense.account_currency != "KES"
                or suspense.root_type != "Liability"
            ):
                frappe.throw(_("Select an active KES liability account for unmatched funds."))

    def validate_sharing(self):
        # The locked company settings serialize account sharing decisions.
        filters = dict(
            company=self.company,
            environment=self.environment,
            collection_account=self.collection_account,
            name=["!=", self.name],
        )
        if self.shared_account in (1, "1"):
            filters["shared_account"] = 0
        if frappe.db.get_value(BILL, filters, for_update=True):
            frappe.throw(
                _(
                    "Approve sharing on every M-Pesa account using this account or choose a separate account."
                )
            )


def on_doctype_update():
    frappe.db.add_unique(BILL, ["environment", "shortcode"])
    frappe.db.add_index(BILL, ["company", "environment", "collection_account"])
