"""Authorize and lock finance work before touching claims, credit or evidence."""

import json
from dataclasses import dataclass

import frappe
from frappe.utils import now

from weft_mpesa.environment import provisioned

from .. import posting_workflow as wf
from ..configuration import authorized
from ..controls import ACCESS, FINANCE, WORKFLOWS, blocked, individual
from ..policies.finance import amount
from ..posting import _scope
from ..receipt_records import append_record
from ..transactions import REGISTER, from_verified
from .accounting import PE, money

REFUND = FINANCE["refund"]
REVERSAL = FINANCE["reversal"]
REALLOC = FINANCE["reallocation"]


def require(ok, message):
    if not ok:
        frappe.throw(frappe._(message))


def parse(value):
    try:
        return amount(value)
    except ValueError as error:
        frappe.throw(str(error))


def manager():
    if "Accounts Manager" not in frappe.get_roles() or not individual():
        raise frappe.PermissionError


def access(bill, external=False):
    authorized("Company", bill.company)
    if not provisioned(bill):
        raise frappe.PermissionError
    if external:
        if not frappe.db.exists(
            ACCESS,
            dict(
                actor=frappe.session.user,
                company=bill.company,
                account=bill.name,
                enabled=1,
                can_finance=1,
                branch=bill.branch or ["is", "not set"],
                profile=["is", "not set"],
            ),
        ):
            raise frappe.PermissionError
    else:
        manager()


@dataclass(frozen=True)
class Source:
    receipt: object
    bill: object
    settings: object
    posting: object
    entry: object


def source(key, external=False, matching=False, *, lock=True):
    receipt, bill, settings = _scope(key, lock=lock)
    access(bill, external)
    payment = from_verified(receipt)
    facts = frappe.db.get_value(
        REGISTER, payment.name, ["status", "receipt"], as_dict=True, for_update=lock
    )
    require(
        facts and facts.status == "Verified" and facts.receipt == key,
        "Check independent receipt verification.",
    )
    post = authorized(wf.POSTING, key, lock=lock)
    require(post.company == bill.company and post.receipt == key, "Check the original posting.")
    entry = None
    if not matching:
        require(post.entry, "A linked Payment Entry is required.")
        entry = authorized(PE, post.entry, lock=lock)
        validate_entry(entry, bill, receipt, post.customer)
    return Source(receipt, bill, settings, post, entry)


def validate_entry(entry, bill, receipt, customer):
    require(
        customer
        and entry.party == customer
        and entry.company == bill.company
        and entry.party_type == "Customer"
        and entry.docstatus == 1
        and entry.payment_type == "Receive"
        and entry.paid_to == bill.collection_account
        and entry.reference_no == receipt.transaction_id
        and entry.paid_to_account_currency == entry.paid_from_account_currency == "KES"
        and money(entry.paid_amount) == money(entry.received_amount) == money(receipt.amount_kes),
        "Check the submitted payment, customer, account, amount and receipt reference.",
    )
    authorized("Customer", customer)


def snapshot(settings, operation, bill):
    kind = WORKFLOWS[operation]
    require(
        not blocked(settings, bill, operation)
        and not frappe.db.exists("Workflow", dict(document_type=kind, is_active=1)),
        "Resolve conflicting account or workflow settings first.",
    )
    return json.dumps(policy(settings, operation))


def policy(settings, operation):
    kind = WORKFLOWS[operation]
    override = settings.get(operation + "_approval")
    mode = override or settings.approval_policy
    template = settings.get(operation + "_template") or (
        settings.posting_template if operation == "matching" and not override else None
    )
    if template:
        data = json.loads(wf.template_snapshot(template, kind, mode))
    else:
        require(
            mode in ("Maker-checker", "Single approver"),
            "Select an editable workflow for this operation first.",
        )
        data = dict(steps=wf._template(mode == "Maker-checker"))
    data.update(revision=settings.revision, mode=mode)
    reserved = {
        "Confirm recipient",
        "Link correction",
        "Confirm failed transfer",
        "Resolve conflict",
        "Report transfer",
        "Verify",
        "Start execution",
        "Send Refund",
        "Cancel request",
        "Retry accounting",
        "Return for correction",
        "Withdraw proposal",
        "Post",
        "Locate receipt",
        "Dismiss report",
    }
    require(
        not any(step["action"] in reserved for step in data["steps"]),
        "Rename workflow actions that overlap finance buttons.",
    )
    return data


def validate_templates(settings, old):
    for op in WORKFLOWS:
        fields = [op + "_approval", op + "_template"]
        if any(
            (settings.get(field) or "") != ((old.get(field) if old else None) or "")
            for field in fields
        ) or (
            settings.get(op + "_template")
            and old
            and settings.approval_policy != old.approval_policy
        ):
            policy(settings, op)


def history(doc, action):
    return (doc.history or "") + f"{now()} · {frappe.session.user} · {action}\n"


def save(doc, action, **values):
    values.update(history=history(doc, action), revision=doc.revision + 1)
    frappe.db.set_value(doc.doctype, doc.name, values)
    doc.update(values)


def create(ctx, op, reason, **fields):
    require(isinstance(reason, str) and 0 < len(reason.strip()) <= 500, "Give a short reason.")
    name = frappe.generate_hash(length=20)
    actor = frappe.session.user
    append_record(
        FINANCE[op],
        name,
        company=ctx.bill.company,
        account=ctx.bill.name,
        receipt=ctx.receipt.name if ctx.receipt else None,
        source_entry=ctx.entry.name if ctx.entry else None,
        customer=ctx.entry.party if ctx.entry else None,
        reason=reason,
        proposed_by=actor,
        revision=1,
        workflow_state=wf.START,
        status="Awaiting approval",
        history=f"{now()} · {actor} · Submitted\n",
        policy_snapshot=snapshot(ctx.settings, op, ctx.bill),
        **fields,
    )
    stored = frappe.db.get_value(FINANCE[op], name, "amount_kes", for_update=True)
    require(
        money(stored) == money(fields["amount_kes"]),
        "Check KES precision before submitting this request.",
    )
    return name


def steps(doc):
    if doc.status != "Awaiting approval" or not individual():
        return []
    choices = wf.available(doc)
    resolver = json.loads(doc.policy_snapshot).get("resolver") if doc.get("resolution") else None
    if (
        doc.get("alternate") and doc.proposed_by == frappe.session.user
    ) or resolver == frappe.session.user:
        return [s for s in choices if s["next_state"] not in (wf.DONE, wf.DENIED)]
    return choices


def decide(doc, action):
    match = [r for r in steps(doc) if r["action"] == action]
    if len(match) != 1:
        raise frappe.PermissionError
    stage = match[0]["next_state"]
    changes = dict(
        workflow_state=stage,
        requested_by=doc.requested_by or frappe.session.user,
        policy_snapshot=wf.reviewed(doc.policy_snapshot),
    )
    if stage == wf.DENIED:
        changes["status"] = "Declined"
        if doc.doctype == REFUND:
            changes["reserved"] = 0
    elif stage == wf.DONE:
        changes["status"] = "Approved"
    save(doc, action, **changes)
    return stage == wf.DONE
