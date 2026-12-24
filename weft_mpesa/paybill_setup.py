"""Resolve callback destinations and registration state from trusted saved settings."""

import hashlib

import frappe
from frappe import _
from frappe.utils.password import get_encryption_key

from weft_mpesa.environment import provisioned

from .configuration import BILL, authorized, effective, settings_for
from .daraja.callback_urls import callback_urls, public_origin, route_path
from .daraja.client import check
from .daraja.registration import register
from .routing import credentials_for


def isolated():
    """Return True when the site is in isolated/restored mode (scheduler paused and emails muted)."""
    return frappe.conf.get("pause_scheduler") and frappe.conf.get("mute_emails")


def callback_origin(bill):
    """Resolve the validated public HTTPS origin from account override or site URL."""
    base = bill.callback_base_url or frappe.utils.get_url(allow_header_override=False)
    if not bill.callback_base_url and base == f"http://{frappe.local.site}":
        # TLS may terminate upstream. Never derive the hostname from request headers.
        if getattr(getattr(frappe.local, "request", None), "is_secure", False):
            base = f"https://{frappe.local.site}"
    return public_origin(base)


def destinations(bill):
    """Build signed sandbox callback URLs for validation, confirmation and STK channels."""
    if not provisioned(bill) or isolated():
        return {}
    legacy = callback_urls(bill.name, bill.environment, frappe.conf)
    origin = callback_origin(bill)
    if not origin:
        return legacy
    urls = {}
    for channel in ("validation", "confirmation", "stk"):
        pin = "weft_sandbox_stk" if channel == "stk" else "weft_sandbox_c2b"
        if (
            bill.environment == "Sandbox"
            and bill.name == frappe.conf.get(pin)
            and frappe.conf.get("weft_sandbox_callback_urls")
        ):
            continue
        urls[channel] = origin + route_path(
            bill.name, channel, frappe.local.site, get_encryption_key()
        )
    return {**urls, **legacy}


def registration_state(bill, settings, policy, urls):
    timeout = policy["timeout_action"]
    target = "|".join(
        (bill.shortcode, timeout, urls.get("validation", ""), urls.get("confirmation", ""))
    )
    fingerprint = hashlib.sha256(target.encode()).hexdigest()
    same = fingerprint == bill.registration_target
    status = (
        bill.registration_status if same or bill.registration_status == "Unknown" else "Pending"
    )
    revision = hashlib.sha256(
        f"{fingerprint}:{bill.revision}:{bill.modified}:{settings.revision}:{status}".encode()
    ).hexdigest()
    reason = ""
    if not provisioned(bill) or isolated():
        reason = "offline"
    elif policy["c2b"] != "Enabled":
        reason = "disabled"
    elif not {"validation", "confirmation"} <= urls.keys():
        reason = "address"
    elif bill.pending_review or settings.pending_review:
        reason = "review"
    elif not settings.paused:
        reason = "pause"
    elif not bill.consumer_key or not bill.consumer_secret:
        reason = "credentials"
    return dict(
        status=status,
        timeout=timeout,
        target=fingerprint,
        revision=revision,
        reason=reason,
        settings=settings.name,
        same_target=same,
        code=bill.registration_code,
        attempted=bill.registration_time,
    )


def _locked_registration(name, revision):
    bill = authorized(BILL, name, lock=True)
    bill.check_permission("write")
    authorized("Company", bill.company)
    if frappe.session.user != "Administrator" and "Accounts Manager" not in frappe.get_roles():
        frappe.throw(_("Only Accounts Managers can register callbacks."), frappe.PermissionError)
    settings = settings_for(bill.company, bill.environment, lock=True)
    urls = destinations(bill)
    state = registration_state(bill, settings, effective(settings, bill), urls)
    if state["revision"] != revision or state["reason"]:
        frappe.throw(_("Registration unavailable or settings changed. Reload the M-Pesa account."))
    return bill, state, urls


@frappe.whitelist(methods=["POST"])
def reconcile_registration(name: str, revision: str, outcome: str) -> None:
    """Record an operator's independent check. Never dispatch a retry here."""
    bill, state, _urls = _locked_registration(name, revision)
    if state["status"] != "Unknown" or outcome not in ("matched", "absent"):
        frappe.throw(_("Check the unresolved attempt with Safaricom first."))
    if outcome == "matched" and not state["same_target"]:
        frappe.throw(_("The current destinations differ from the prior attempt."))
    status = "Accepted" if outcome == "matched" else "Retry cleared"
    frappe.db.set_value(BILL, name, "registration_status", status)
    bill.add_comment(
        "Comment", _("Safaricom registration checked by operator. Result {0}.").format(status)
    )


@frappe.whitelist(methods=["POST"])
def register_urls(name: str, revision: str) -> str:
    """Register the account's saved sandbox C2B validation and confirmation URLs with Daraja."""
    bill, state, urls = _locked_registration(name, revision)
    if state["status"] not in ("Pending", "Rejected", "Retry cleared"):
        frappe.throw(_("Resolve the existing registration before sending another request."))
    result = register(
        credentials_for(name, include_passkey=False),
        urls["validation"],
        urls["confirmation"],
        state["timeout"],
    )
    frappe.db.set_value(
        BILL,
        name,
        {
            "registration_status": result.status,
            "registration_target": state["target"],
            "registration_time": frappe.utils.now_datetime(),
            "registration_code": result.code,
        },
    )
    return result.status


@frappe.whitelist(methods=["POST"])
def validate_credentials(name: str, revision: int) -> str:
    """Check saved sandbox OAuth credentials only. Never return a provider payload."""
    bill = authorized(BILL, name)
    bill.check_permission("write")
    authorized("Company", bill.company)
    if isolated() or not provisioned(bill):
        frappe.throw(_("Credential checks require a connected, provisioned account."))
    if bill.revision != revision:
        frappe.throw(_("Reload the M-Pesa account before testing changed credentials."))
    if not bill.consumer_key or not bill.consumer_secret:
        frappe.throw(_("Save the consumer key and secret first."))
    return check(credentials_for(name, include_passkey=False))
