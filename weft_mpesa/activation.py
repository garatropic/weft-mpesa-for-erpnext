"""Server-owned sandbox checklist. Changes invalidate only dependent evidence."""

import json

import frappe
from frappe import _

from weft_mpesa.environment import provisioned

from . import posting_workflow as workflow
from .activation_config import checks, state, version
from .configuration import BILL, authorized, settings_for
from .controls import individual
from .receipt_records import append_record


def active(bill, settings):
    data = state(bill)
    if not provisioned(bill) or not data.get("active"):
        return False
    tests = checks(bill, settings)
    return data["active"] == version(bill, settings, tests) and data.get("passed") == tests


def _review(bill, settings):
    mode = bill.activation_approval or settings.approval_policy
    if mode in ("Single approver", "Maker-checker"):
        return workflow.snapshot(
            frappe._dict(activation_approval=mode, revision=settings.revision), "activation"
        )
    return (
        workflow.template_snapshot(settings.posting_template, workflow.POSTING, mode)
        if settings.posting_template
        else None
    )


def _actions(data, policy, key):
    if not policy:
        return []
    pending = data.get("pending") or {}
    if pending.get("version") != key or pending.get("policy") != policy:
        pending = {}
    doc = frappe._dict(
        status="Awaiting approval",
        workflow_state=pending.get("stage", workflow.START),
        policy_snapshot=policy,
        requested_by=pending.get("maker"),
    )
    return [
        s
        for s in workflow.available(doc)
        if frappe.session.user not in pending.get("reviewers", [])
    ]


def summary(bill, settings):
    if not provisioned(bill):
        return dict(message=_("Account not provisioned for this site."))
    if bill.environment == "Production":
        from .finance.payout import fingerprint, mapping

        data = state(bill)
        route = mapping(bill)
        refund = fingerprint(bill, settings)
        key = version(bill, settings, checks(bill, settings))
        return dict(
            production=True,
            refund=refund,
            refund_active=bool(refund and data.get("refund_active") == refund),
            refund_pending=bool(refund and data.get("refund_pending") == refund),
            funding=[route.get("shortcode"), route.get("ledger"), route.get("max_kes")]
            if refund
            else [],
            version=key,
            active=active(bill, settings),
            pending=bool(data.get("live_maker") and data.get("live_version") == key),
        )
    data = state(bill)
    tests = checks(bill, settings)
    key = version(bill, settings, tests)
    missing = [k for k, v in tests.items() if data.get("passed", {}).get(k) != v]
    ready = not missing and len(tests) > 2 and not (settings.pending_review or bill.pending_review)
    enabled = active(bill, settings)
    actions = _actions(data, _review(bill, settings), key) if ready and not enabled else []
    instructions = []
    if len(tests) == 2:
        instructions.append(_("Enable a collection channel."))
    if not bill.consumer_key or not bill.consumer_secret:
        instructions.append(_("Save the sandbox consumer key and secret."))
    if "stk" in tests and not bill.passkey:
        instructions.append(_("Save the STK passkey."))
    if "c2b" in tests and (not bill.external_validation or bill.registration_status != "Accepted"):
        instructions.append(_("Register C2B URLs and confirm external validation with Safaricom."))
    if bill.pending_review or settings.pending_review:
        instructions.append(_("Resolve pending settings changes before continuing."))
    return dict(
        version=key,
        checks=list(tests),
        missing=missing,
        active=enabled,
        paused=settings.paused,
        actions=[s["action"] for s in actions],
        result=data.get("result"),
        pending_stk=bool(data.get("prompt")),
        uncertain=bool(data.get("uncertain")),
        message=" ".join(instructions),
    )


def locked(name, expected):
    bill = authorized(BILL, name, lock=True)
    bill.check_permission("write")
    authorized("Company", bill.company)
    if (
        bill.environment != "Sandbox"
        or not individual()
        or "Accounts Manager" not in frappe.get_roles()
    ):
        raise frappe.PermissionError
    settings = settings_for(bill.company, "Sandbox", lock=True)
    tests = checks(bill, settings)
    if version(bill, settings, tests) != expected or settings.pending_review or bill.pending_review:
        frappe.throw(_("Reload the account and resolve pending settings changes."))
    bill.validate_accounts()
    bill.validate_sharing()
    return bill, settings, tests, state(bill)


def save(bill, data, event, configuration, evidence=None):
    append_record(
        "Weft Activation Check",
        frappe.generate_hash(length=24),
        company=bill.company,
        account=bill.name,
        environment=bill.environment,
        outcome=event,
        configuration=configuration,
        evidence=evidence,
    )
    frappe.db.set_value(BILL, bill.name, "activation_state", json.dumps(data))
    bill.add_comment(
        "Comment", _("Account activation · {0}").format(frappe.utils.escape_html(event))
    )


@frappe.whitelist(methods=["POST"])
def approve(name: str, expected: str, action: str) -> None:
    bill, settings, tests, data = locked(name, expected)
    policy = _review(bill, settings)
    if (
        len(tests) < 3
        or data.get("passed") != tests
        or data.get("active") == expected
        or (data.get("uncertain") or data.get("prompt"))
    ):
        frappe.throw(_("Complete the current checks before activation."))
    step = next((s for s in _actions(data, policy, expected) if s["action"] == action), None)
    if not step:
        raise frappe.PermissionError
    stage = step["next_state"]
    pending = data.pop("pending", {})
    if stage == workflow.DONE:
        data["active"] = expected
    elif stage != workflow.DENIED:
        if pending.get("version") != expected or pending.get("policy") != policy:
            pending = dict(version=expected, policy=policy, maker=frappe.session.user, reviewers=[])
        pending["stage"] = stage
        pending["reviewers"].append(frappe.session.user)
        data["pending"] = pending
    save(bill, data, action, expected)


@frappe.whitelist(methods=["POST"])
def production(name: str, expected: str, review: bool = False) -> None:
    """Require separate setup and finance attestations tied to the current configuration."""
    from .paybill_setup import isolated

    bill = authorized(BILL, name, lock=True)
    bill.check_permission("write")
    authorized("Company", bill.company)
    if (
        not individual()
        or "Accounts Manager" not in frappe.get_roles()
        or bill.environment != "Production"
        or not provisioned(bill)
        or isolated()
    ):
        raise frappe.PermissionError
    settings = settings_for(bill.company, bill.environment, lock=True)
    tests = checks(bill, settings)
    data = state(bill)
    if (
        not settings.paused
        or settings.pending_review
        or bill.pending_review
        or expected != version(bill, settings, tests)
        or len(tests) < 3
        or not bill.consumer_key
        or not bill.consumer_secret
        or ("stk" in tests and not bill.passkey)
        or (
            "c2b" in tests
            and (bill.registration_status != "Accepted" or not bill.external_validation)
        )
    ):
        frappe.throw(_("Pause collections and confirm the current account setup first."))
    bill.validate_accounts()
    bill.validate_sharing()
    if review:
        if (
            not data.get("live_maker")
            or data["live_maker"] == frappe.session.user
            or data.get("live_version") != expected
        ):
            raise frappe.PermissionError
        data.update(active=expected, passed=tests)
        del data["live_maker"]
    else:
        data.update(live_maker=frappe.session.user, live_version=expected)
        data.pop("active", None)
    save(bill, data, "Production approved" if review else "Production setup confirmed", expected)


@frappe.whitelist(methods=["POST"])
def refund_route(name: str, expected: str, review: bool = False) -> None:
    """Review the production funding route independently of collection activation."""
    from .finance.common import manager
    from .finance.payout import fingerprint
    from .paybill_setup import isolated

    manager()
    bill = authorized(BILL, name, lock=True)
    bill.check_permission("write")
    authorized("Company", bill.company)
    settings = settings_for(bill.company, bill.environment, lock=True)
    if (
        bill.environment != "Production"
        or isolated()
        or not expected
        or settings.pending_review
        or bill.pending_review
        or expected != fingerprint(bill, settings)
    ):
        raise frappe.PermissionError
    data = state(bill)
    if review:
        if data.get("refund_pending") != expected or data.get("refund_maker") in (
            None,
            frappe.session.user,
        ):
            raise frappe.PermissionError
        data.update(refund_active=expected)
        data.pop("refund_pending")
    else:
        data.update(refund_pending=expected, refund_maker=frappe.session.user)
        data.pop("refund_active", None)
    save(bill, data, "Refund route approved" if review else "Refund route confirmed", expected)
