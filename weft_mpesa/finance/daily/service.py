"""Serialize requests under the collection account, including API replays."""

import json

import frappe
from frappe.utils import now

from ... import posting_workflow as wf
from ...configuration import authorized
from ...controls import DAILY
from ...payment_replay import once
from ...receipt_records import append_record
from ..common import decide, require, save, snapshot, steps
from . import ledger, pool, proposals
from .access import day_key, scope
from .evidence import current


def submit(account, op, day, key, revision, data, *, external=False):
    """Idempotently create a daily review, opening balance, settlement or fee proposal."""
    require(op in DAILY and isinstance(data, dict), "Select a daily operation.")
    if external and op not in ("settlement", "fees"):
        raise frappe.PermissionError
    ctx = scope(account, lock=True, external=external, submit=True)
    day = day_key(day)

    def create():
        activity = current(ctx)
        require(
            revision == proposals.revision(ctx, activity),
            "Activity changed. Refresh before submitting.",
        )
        reason = data.get("reason", "")
        require(isinstance(reason, str) and len(reason) <= 500, "Use a short explanation.")
        baseline, value, fields = proposals.prepare(ctx, op, activity, day, data)
        policy = json.loads(snapshot(ctx.settings, op, ctx.bill))
        policy.update(
            manual=bool(ctx.settings.get(op + "_manual")), gate=bool(ctx.settings.get(op + "_gate"))
        )
        name = frappe.generate_hash(length=20)
        actor = frappe.session.user
        append_record(
            DAILY[op],
            name,
            company=ctx.bill.company,
            account=account,
            day=day,
            status="Awaiting approval",
            workflow_state=wf.START,
            revision=1,
            proposed_by=actor,
            reason=reason,
            baseline=json.dumps(baseline, sort_keys=True),
            amount_kes=format(value, ".2f"),
            history=f"{now()} · {actor} · Submitted\n",
            policy_snapshot=json.dumps(policy),
            **fields,
        )
        return dict(operation=op, request_id=name, status="Awaiting approval")

    return once(key, [op, account, day, revision, data], create, company=ctx.bill.company)


def load(op, name, lock=False):
    """Load an authorized daily operation record and its parent M-Pesa account scope."""
    require(op in DAILY, "Select a daily operation.")
    doc = authorized(DAILY[op], name)
    ctx = scope(doc.account, lock=lock)
    if lock:
        doc = authorized(DAILY[op], name, lock=True)
    if (doc.company, doc.account) != (ctx.bill.company, ctx.bill.name):
        raise frappe.PermissionError
    return ctx, doc


def actions(op, doc):
    """Return the permitted workflow or recovery actions for the current user on a daily record."""
    if doc.status == "Awaiting approval" and doc.proposed_by == frappe.session.user:
        return [*[r["action"] for r in steps(doc)], "Withdraw proposal"]
    if op in ("settlement", "fees") and doc.status in ("Approved", "Accounting retry"):
        return ["Post" if doc.status == "Approved" else "Retry accounting", "Return for correction"]
    return [r["action"] for r in steps(doc)]


def post(ctx, op, doc, activity):
    """Validate sign-off gates and pool balance, then post the native settlement or fee voucher."""
    proposals.validate(ctx, op, doc, activity)
    if json.loads(doc.policy_snapshot)["gate"] or ctx.settings.get(op + "_gate"):
        days = set(json.loads(doc.baseline)["days"])
        if op == "settlement":
            # An API caller cannot evade the gate by omitting contributing receipts.
            start, _ = pool.opening(ctx)
            days.update(
                r["day"]
                for r in activity
                if start <= r["day"] <= str(doc.day)
                and (r["eligible"] or r["kind"] in ("Fee", "Transfer"))
            )
        for day in sorted(days):
            if proposals.signed(ctx, activity, day) != "Signed":
                save(doc, "Held", detail=f"Review and sign {day} before posting.")
                return
    if op == "settlement":
        if not pool.reconciles(ctx, activity, str(doc.day)):
            save(
                doc,
                "Held",
                detail="Reconcile the collection balance and pending deductions before posting.",
            )
            return
        require(
            not frappe.db.get_value(
                "Payment Entry",
                dict(
                    company=doc.company,
                    paid_from=ctx.bill.collection_account,
                    reference_no=doc.transfer,
                    docstatus=["!=", 2],
                ),
                "name",
                for_update=True,
            ),
            "Check the existing transfer in Payment Entry.",
        )
    writer = ledger.transfer if op == "settlement" else ledger.charge
    frappe.db.savepoint("daily_accounting")
    try:
        entry = writer(ctx.bill, doc)
        save(doc, "Posted " + entry, status="Posted", entry=entry, detail="")
    except (frappe.ValidationError, frappe.PermissionError):
        frappe.db.rollback(save_point="daily_accounting")
        save(
            doc,
            "Posting failed",
            status="Accounting retry",
            detail="Check ledger settings, posting period and permissions. Retry accounting.",
        )


def act(op, name, revision, action):
    """Apply a revision-checked staff transition to a daily review, opening, settlement or fee."""
    ctx, doc = load(op, name, lock=True)
    if doc.status == "Posted":
        require(ledger.consistent(ctx, doc, op), "Check the original accounting entry.")
        return doc.entry
    require(
        doc.revision == revision and action in actions(op, doc),
        "Refresh this request and check the permitted action.",
    )
    if (
        action == "Withdraw proposal"
        and doc.proposed_by == frappe.session.user
        and doc.status == "Awaiting approval"
    ):
        save(doc, action, status="Declined", detail="Withdrawn by preparer.")
        return
    if action == "Return for correction" and doc.status in ("Approved", "Accounting retry"):
        save(
            doc, action, status="Declined", detail="Submit a corrected proposal for fresh approval."
        )
        return
    activity = current(ctx)
    if doc.status == "Awaiting approval":
        next_step = next(r for r in steps(doc) if r["action"] == action)
        if next_step["next_state"] == wf.DONE:
            proposals.validate(ctx, op, doc, activity)
        if not decide(doc, action):
            return
        if op == "daily":
            save(doc, "Signed", reviewer=frappe.session.user, signed_at=now())
            return
        if op == "opening" or json.loads(doc.policy_snapshot)["manual"]:
            return
    post(ctx, op, doc, activity)
    return doc.get("entry")
