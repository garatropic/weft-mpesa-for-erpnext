"""Stage sensitive edits against the saved company policy. Never stage passwords."""

import json

import frappe
from frappe import _

from .configuration import BILL, COMPANY, authorized, settings_for

_COMMON = (
    "daily_signoff",
    "approval_policy",
    "validation_mode",
    "timeout_action",
    "customer_accounts",
    "overpayments",
    "partial_payments",
    "settled_invoices",
    "posting",
    "c2b",
    "stk",
    "refund_requests",
    "payer_phone",
    "max_kes",
)
_FIELDS = {
    COMPANY: (
        *_COMMON,
        "link_days",
        "continue_payment",
        "auto_refund",
        "invite_email",
        "invite_sms",
        "invite_whatsapp",
        "manual_verification",
        "allow_exceptions",
        "settlement_gate",
        "fees_gate",
        "settlement_manual",
        "fees_manual",
        "alternate_destination",
        *(
            f"{op}_{suffix}"
            for op in (
                "matching",
                "reallocation",
                "refund",
                "reversal",
                "opening",
                "settlement",
                "fees",
                "daily",
            )
            for suffix in ("approval", "template")
        ),
        "advance_posting",
        "advance_approval",
        "invoice_approval",
        "unmatched_approval",
        "checkout_approval",
        "excess_approval",
        "fallback_approval",
        "reservation_minutes",
        "posting_retries",
        "confirmation_code",
        "checkout_review",
        "excess_review",
        "fallback_review",
        "default_paybill",
        "paused",
    ),
    BILL: (
        *_COMMON,
        "activation_approval",
        "activation_reason",
        "collection_account",
        "settlement_bank",
        "other_banks",
        "fee_account",
        "fee_center",
        "mode_of_payment",
        "suspense_account",
        "branch",
        "shared_account",
        "callback_base_url",
        "stk_shortcode",
        "external_validation",
    ),
}
# Only the in-process decision path can supply this identity.
_DECISION = object()


def snapshot(doc):
    return {
        key: str(int(doc.get(key) or 0))
        if doc.meta.get_field(key).fieldtype == "Check"
        else str(doc.get(key) or "")
        for key in _FIELDS[doc.doctype]
    }


def changes(old, new):
    return {
        key: value
        for key, value in new.items()
        if old[key] != value and not (key == "paused" and value == "1")
    }


def describe(doc, settings):
    pending = json.loads(doc.pending_review or "null")
    if pending and pending.get("template"):
        pending["actions"] = [step["action"] for step in _steps(pending)]
    doc.set_onload(
        "settings_review",
        dict(
            values=snapshot(doc),
            policy=settings.approval_policy,
            activation_policy=doc.get("activation_approval") or settings.approval_policy,
            revision=settings.revision,
            pending=pending,
        ),
    )


def stage(doc, settings):
    old = doc.get_doc_before_save()
    doc.pending_review = old.pending_review if old else None
    if not old:
        return
    if doc.get("_review_marker") is _DECISION:
        doc.pending_review = doc._next_review
        return
    delta = changes(snapshot(old), snapshot(doc))
    if not delta:
        if doc.doctype == COMPANY and doc.paused and not old.paused:
            doc.pending_review = None
        return
    if old.pending_review:
        frappe.throw(_("Resolve the pending settings review before requesting another change."))
    expected = dict(changes=delta, revision=settings.revision, document=old.revision)
    if doc.get("reviewed_changes") != expected:
        frappe.throw(_("Review the current settings and confirm these changes before saving."))
    policy = settings.approval_policy
    if doc.doctype == BILL and "activation_approval" in delta:
        if set(delta) - {"activation_approval", "activation_reason"}:
            frappe.throw(_("Review activation approval separately from other sensitive settings."))
        if not (doc.activation_reason or "").strip():
            frappe.throw(_("Record the reason for changing activation approval."))
        policy = old.activation_approval or settings.approval_policy
    if policy == "Single approver":
        return
    # Native custom workflows still validate doc.save(). Require at least one independent review.
    pending = dict(
        changes=delta,
        maker=frappe.session.user,
        reviewers=[],
        policy=policy,
        company_revision=settings.revision if doc.doctype == BILL else None,
    )
    if "activation_approval" in delta and policy == "Custom workflow":
        from .activation import _review

        template = _review(old, settings)
        if not template:
            frappe.throw(_("Adopt the current workflow before changing activation approval."))
        pending.update(template=template, stage="Weft Proposed")
    doc.pending_review = json.dumps(pending)
    for field in delta:
        doc.set(field, old.get(field))


def _steps(pending):
    from .posting_workflow import available

    return available(
        frappe._dict(
            status="Awaiting approval",
            policy_snapshot=pending["template"],
            workflow_state=pending["stage"],
            requested_by=pending["maker"],
        )
    )


@frappe.whitelist(methods=["POST"])
def decide(doctype: str, name: str, revision: int, action: str) -> None:
    if doctype not in _FIELDS:
        frappe.throw(_("Invalid review request."))
    doc = authorized(doctype, name, lock=True)
    doc.check_permission("write")
    authorized("Company", doc.company)
    if doc.revision != revision or not doc.pending_review:
        frappe.throw(_("This request changed. Reload before reviewing."))
    pending = json.loads(doc.pending_review)
    user = frappe.session.user
    from .controls import individual

    if not individual():
        raise frappe.PermissionError
    custom = pending.get("template") and action.startswith("workflow:")
    if (
        action != "withdraw"
        and not custom
        and (pending.get("template") or action not in ("approve", "reject"))
    ):
        raise frappe.PermissionError
    maker = pending["maker"] == user
    if (action == "withdraw") != maker or user in pending["reviewers"]:
        frappe.throw(
            _("A different Accounts Manager must review this request."), frappe.PermissionError
        )
    doc._review_marker = _DECISION
    doc._next_review = None
    if action == "approve" or custom:
        if doctype == BILL:
            settings = settings_for(doc.company, doc.environment, lock=True)
            if settings.revision != pending["company_revision"]:
                frappe.throw(_("Company settings changed. Withdraw or reject and submit again."))
        if custom:
            from .posting_workflow import DENIED, DONE

            step = next((s for s in _steps(pending) if s["action"] == action[9:]), None)
            if not step:
                raise frappe.PermissionError
            pending["stage"] = step["next_state"]
        pending["reviewers"].append(user)
        if custom and pending["stage"] == DENIED:
            pass
        elif (custom and pending["stage"] != DONE) or (
            pending["policy"] == "Multi-stage" and len(pending["reviewers"]) < 2
        ):
            doc._next_review = json.dumps(pending)
        else:
            doc.update(pending["changes"])
    doc.save()
    doc.add_comment(
        "Comment", _("Settings review decision {0} for revision {1}.").format(action, revision)
    )
