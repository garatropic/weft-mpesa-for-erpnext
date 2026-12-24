"""Configuration fingerprints preserve evidence separately from activation decisions."""

import json

import frappe
from frappe import _

from .configuration import effective
from .paybill_setup import destinations
from .payment_replay import digest
from .policies.settings import DEFAULTS


def protect_company(settings, old):
    # Pausing and resuming collections must never require another activation.
    fields = (*DEFAULTS, "fifo_order", "advance_posting", "advance_approval")
    settings.activation_revision = old.activation_revision if old else None
    if old and any(old.get(k) != settings.get(k) for k in fields):
        settings.activation_revision = frappe.generate_hash(length=20)


PREVIEW_FIELDS = [
    "name",
    "company",
    "environment",
    "account_type",
    "shortcode",
    "branch",
    "pending_review",
    "stk_shortcode",
    "callback_base_url",
    "passkey",
    "consumer_key",
    "consumer_secret",
    "collection_account",
    "mode_of_payment",
    "suspense_account",
    "shared_account",
    "registration_status",
    "registration_time",
    "activation_approval",
    "external_validation",
    "activation_state",
    *DEFAULTS,
]


def state(bill):
    return json.loads(bill.get("activation_state") or "{}")


def protect(bill, old):
    data = state(old) if old else {}
    if not old and bill.activation_approval:
        frappe.throw(_("Save the account before requesting an approval override."))
    if bill.activation_approval and not (bill.activation_reason or "").strip():
        frappe.throw(_("Explain why this account needs an approval override."))
    for key in ("consumer_key", "consumer_secret", "passkey"):
        value = bill.get(key)
        if (value and str(value).strip("*")) or (old and old.get(key) and not value):
            data[key + "_version"] = frappe.generate_hash(length=20)
    bill.activation_state = json.dumps(data)
    if old:
        fields = (
            "activation_approval",
            "branch",
            "collection_account",
            "mode_of_payment",
            "suspense_account",
            "shared_account",
            "external_validation",
            "callback_base_url",
            "stk_shortcode",
            *DEFAULTS,
        )
        if data != state(old) or any(old.get(k) != bill.get(k) for k in fields):
            data.pop("active", None)
            data.pop("pending", None)
            data["revision"] = frappe.generate_hash(length=20)
            bill.activation_state = json.dumps(data)


def checks(bill, settings):
    policy = effective(settings, bill)
    data = state(bill)
    urls = destinations(bill)
    scope = (bill.name, bill.company, bill.environment, bill.account_type, bill.shortcode)
    credentials = digest(
        scope, data.get("consumer_key_version"), data.get("consumer_secret_version")
    )
    tests = dict(
        simulation=digest(
            scope,
            bill.collection_account,
            bill.mode_of_payment,
            bill.branch,
            bill.suspense_account,
            bill.shared_account,
            {
                k: v
                for k, v in policy.items()
                if k
                not in (
                    "approval_policy",
                    "retry_policy",
                    "matching",
                    "daily_signoff",
                    "cutoff_hour",
                    "timeout_action",
                )
            },
            settings.get("advance_posting"),
        ),
        credentials=credentials,
    )
    if policy["c2b"] == "Enabled":
        tests["c2b"] = digest(
            credentials,
            urls.get("validation"),
            urls.get("confirmation"),
            policy["timeout_action"],
            policy["validation_mode"],
            bill.external_validation,
            bill.registration_status,
            bill.registration_time,
        )
    if policy["stk"] == "Enabled":
        tests["stk"] = digest(
            credentials, urls.get("stk"), bill.stk_shortcode, data.get("passkey_version")
        )
    return tests


def version(bill, settings, tests):
    return digest(
        tests,
        state(bill).get("revision"),
        settings.get("activation_revision"),
        bill.activation_approval or settings.approval_policy,
        settings.get("advance_approval"),
    )
