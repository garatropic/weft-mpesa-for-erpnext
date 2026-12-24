"""A historical match claims an existing entry without invoking posting."""

from html import unescape

import frappe
from frappe.utils import now

from .. import posting_workflow as wf
from ..configuration import authorized
from ..controls import CLAIM
from ..posting_target import _target
from .accounting import PE, SI
from .common import history, require, snapshot, validate_entry


def candidates(ctx):
    filters = dict(
        company=ctx.bill.company,
        reference_no=ctx.receipt.transaction_id,
        docstatus=1,
        payment_type="Receive",
    )
    return frappe.get_list(
        PE,
        filters=filters,
        fields=["name", "party", "paid_to", "received_amount", "reference_no"],
        limit_page_length=20,
    )


def eligible(ctx, name):
    target = None
    if ctx.bill.account_type != "Till":
        target = _target(ctx.bill, unescape(ctx.receipt.payment_reference or ""))
    if ctx.posting.proposed_invoice:
        invoice = authorized(SI, ctx.posting.proposed_invoice, lock=True)
        require(
            invoice.company == ctx.bill.company and invoice.docstatus == 1 and not invoice.is_pos,
            "Check the proposed invoice.",
        )
        require(
            not target or target[0] == invoice.customer,
            "The proposed invoice belongs to a different customer.",
        )
        target = (invoice.customer, invoice.name)
    require(
        target and (ctx.bill.account_type != "Till" or ctx.posting.proposed_invoice),
        "Confirm the original customer before matching this receipt.",
    )
    if target[1]:
        invoice = authorized(SI, target[1], lock=True)
        require(
            invoice.company == ctx.bill.company and invoice.customer == target[0],
            "Recheck the invoice party.",
        )
    entry = authorized(PE, name, lock=True)
    validate_entry(entry, ctx.bill, ctx.receipt, target[0])
    if ctx.bill.branch:
        require(entry.get("branch") == ctx.bill.branch, "Check the payment branch.")
    rows = frappe.db.get_values(
        PE,
        dict(
            company=ctx.bill.company,
            reference_no=ctx.receipt.transaction_id,
            docstatus=1,
            payment_type="Receive",
        ),
        ["name"],
        limit=2,
        for_update=True,
    )
    require(
        len(rows) == 1 and rows[0][0] == name,
        "Multiple entries share the reference. Review the payment.",
    )
    for field in ("entry", "candidate_entry"):
        require(
            not frappe.db.get_value(
                wf.POSTING, {field: name, "name": ["!=", ctx.receipt.name]}, for_update=True
            ),
            "Another receipt already claims that entry.",
        )
    require(
        frappe.db.get_value(CLAIM, ctx.receipt.name, "status", for_update=True)
        in (None, "Released", "Declined"),
        "Check the checkout claim first.",
    )
    return entry


def propose(ctx, entry, reason):
    doc = ctx.posting
    require(
        doc.status == "Needs review"
        and not doc.entry
        and not doc.candidate_entry
        and 0 < len(reason.strip()) <= 500,
        "Refresh the posting and give a reason for this match.",
    )
    eligible(ctx, entry)
    frappe.db.set_value(
        wf.POSTING,
        doc.name,
        dict(
            candidate_entry=entry,
            match_reason=reason,
            match_snapshot=snapshot(ctx.settings, "matching", ctx.bill),
            match_state=wf.START,
            proposed_by=frappe.session.user,
            requested_by=None,
            status="Match review",
            retry_at=None,
            history=history(doc, "Proposed match " + entry),
        ),
    )
    return doc.name


def steps(doc):
    if doc.status != "Match review":
        return []
    return wf.available(
        frappe._dict(
            status="Awaiting approval",
            policy_snapshot=doc.match_snapshot,
            workflow_state=doc.match_state,
            requested_by=doc.requested_by,
            proposed_by=doc.proposed_by,
        )
    )


def decide(ctx, action):
    doc = ctx.posting
    choices = [step for step in steps(doc) if step["action"] == action]
    if len(choices) != 1:
        raise frappe.PermissionError
    stage = choices[0]["next_state"]
    values = dict(
        match_state=stage,
        history=history(doc, action),
        requested_by=doc.requested_by or frappe.session.user,
        match_snapshot=wf.reviewed(doc.match_snapshot),
    )
    if stage == wf.DENIED:
        values.update(candidate_entry=None, status="Needs review")
    if stage == wf.DONE:
        entry = eligible(ctx, doc.candidate_entry)
        values.update(
            entry=entry.name,
            candidate_entry=None,
            customer=entry.party,
            status="Posted",
            matched_by=frappe.session.user,
            matched_at=now(),
            credit=entry.unallocated_amount,
            allocated=entry.total_allocated_amount,
            detail="Matched an existing Payment Entry.",
        )
    frappe.db.set_value(wf.POSTING, doc.name, values)
