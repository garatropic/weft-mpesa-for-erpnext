"""Payment operation policy and explicit resolution of legacy account overrides."""

import json

import frappe
from frappe import _
from frappe.utils import now

from .configuration import BILL, authorized, settings_for
from .policies.checkout import approval_mode

FINANCE = {
    "matching": "Weft Posting",
    "reallocation": "Weft Reallocation",
    "refund": "Weft Refund Request",
    "reversal": "Weft Reversal",
}
DAILY = {
    "daily": "Weft Daily Review",
    "settlement": "Weft Settlement",
    "fees": "Weft Fee Proposal",
    "opening": "Weft Opening Balance",
}
WORKFLOWS = {**FINANCE, **DAILY}
OPERATIONS = (*WORKFLOWS, "advance", "invoice", "unmatched", "checkout", "excess", "fallback")
ACCESS = "Weft Payment Access"
CLAIM = "Weft Checkout Claim"


def modes(settings):
    return {
        op: approval_mode(settings.approval_policy, settings.get(op + "_approval"))
        for op in OPERATIONS
    }


def blocked(settings, bill, operation):
    legacy = bill.get("approval_policy")
    if not legacy or legacy == modes(settings)[operation]:
        return False
    decision = json.loads(bill.get("legacy_decision") or "{}")
    return (
        decision.get("legacy") != legacy
        or decision.get("rules", {}).get(operation) != modes(settings)[operation]
    )


@frappe.whitelist(methods=["POST"])
def acknowledge(account: str, revision: int, company_revision: int) -> None:
    bill = authorized(BILL, account, lock=True)
    bill.check_permission("write")
    settings = settings_for(bill.company, bill.environment, lock=True)
    settings.check_permission("write")
    if "System Manager" not in frappe.get_roles() or (bill.revision, settings.revision) != (
        revision,
        company_revision,
    ):
        raise frappe.PermissionError
    decision = json.dumps(
        dict(
            legacy=bill.approval_policy,
            rules=modes(settings),
            actor=frappe.session.user,
            time=now(),
        )
    )
    frappe.db.set_value(BILL, account, "legacy_decision", decision)
    bill.add_comment("Comment", _("Confirmed company payment rules.") + " " + decision)


def notify_account(company, account):
    # Only invalidate private screens. Every refresh repeats document access checks.
    for actor in frappe.get_all(
        ACCESS,
        filters=dict(company=company, account=account, enabled=1, can_view=1),
        pluck="actor",
        limit_page_length=200,
    ):
        frappe.publish_realtime("weft.payment.changed", {}, user=actor, after_commit=True)


def individual():
    user = frappe.session.user
    if frappe.db.exists(ACCESS, dict(actor=user, identity_type="Integration")):
        return False
    request = getattr(frappe.local, "request", None)
    if request and request.headers.get("Authorization"):
        return bool(
            frappe.db.exists(
                ACCESS, dict(actor=user, identity_type="Individual", enabled=1, can_approve=1)
            )
        )
    return user != "Guest" and frappe.db.get_value("User", user, "user_type") == "System User"
