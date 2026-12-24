"""Freeze the selected evidence, never the caller's calculation of money."""

import json
from datetime import datetime

import frappe

from ...configuration import authorized
from ...payment_replay import digest
from ...policies.daily import ZERO
from ...policies.reconciliation import EAT
from ..accounting import money
from ..common import require
from . import ledger, pool
from .evidence import summary


def select(activity, codes, kind):
    require(
        isinstance(codes, list)
        and 0 < len(codes) <= 1000
        and all(isinstance(c, str) for c in codes),
        "Select source lines.",
    )
    wanted = set(codes)
    selected = [r for r in activity if r["kind"] == kind and r["code"] in wanted and r["eligible"]]
    require(
        len(selected) == len(codes),
        "Refresh the selection. Check duplicates and unresolved activity.",
    )
    return selected


def signoff(ctx, activity, day, data):
    view = summary(activity, day)
    require(
        not view["exceptions"]
        or (ctx.settings.allow_exceptions and data.get("reason", "").strip()),
        "Resolve the differences or explain them before signing.",
    )
    for row in pool.requests(ctx, "daily"):
        if str(row.day) == day and json.loads(row.baseline)["revision"] == view["revision"]:
            frappe.throw(frappe._("This day has already been submitted."))
    return view, money(view["totals"].get("Matched")), {}


def start(ctx, day, data):
    require(
        not pool.requests(ctx, "opening") and day <= datetime.now(EAT).date().isoformat(),
        "Check the existing opening balance and date.",
    )
    for op in ("settlement", "fees"):
        require(
            not pool.requests(ctx, op),
            "Establish the opening balance before submitting transfers or fees.",
        )
    require(isinstance(data.get("proof"), str) and data["proof"], "Select private evidence.")
    proof = authorized("File", data["proof"])
    require(
        proof.is_private
        and proof.attached_to_doctype == ctx.bill.doctype
        and proof.attached_to_name == ctx.bill.name,
        "Attach private evidence to this M-Pesa account.",
    )
    value = ledger.balance(ctx, day)
    require(
        value >= 0
        and isinstance(data.get("amount"), str)
        and format(value, ".2f") == data["amount"],
        "Confirm the previous closing ledger balance in KES with two decimals.",
    )
    return (
        dict(day=day, proof=proof.name, amount=str(value), collection=ctx.bill.collection_account),
        value,
        dict(proof=proof.name),
    )


def fees(ctx, activity, day, data):
    bill = ctx.bill
    selected = select(activity, data.get("codes"), "Fee")
    used = pool.claimed(ctx, "fees")
    require(
        all(r["day"] == day and r["code"] not in used for r in selected),
        "Choose unclaimed charges from one day.",
    )
    account = data.get("ledger") or bill.fee_account
    center = data.get("cost_center") or bill.fee_center
    if (account, center) != (bill.fee_account, bill.fee_center):
        if ctx.external:
            raise frappe.PermissionError
        bill.check_permission("write")
    ledger.expense(bill, account, center)
    value = -sum((money(r["amount"]) for r in selected), ZERO)
    return selected, value, dict(ledger=account, cost_center=center)


def settlement(ctx, activity, day, data):
    transfer = select(activity, [data.get("transfer")], "Transfer")[0]
    require(
        transfer["day"] == day and transfer["code"] not in pool.claimed(ctx, "settlement"),
        "Select an unclaimed outgoing transfer for this day.",
    )
    bank = data.get("ledger") or ctx.bill.settlement_bank
    ledger.destination(ctx.bill, bank)
    lines = [transfer]
    for field, kind in [("receipts", "Payment"), ("deductions", "Fee")]:
        if data.get(field):
            lines.extend(select(activity, data[field], kind))
    require(all(r["day"] <= day for r in lines), "Select activity through the transfer date.")
    return lines, -money(transfer["amount"]), dict(ledger=bank, transfer=transfer["code"])


def prepare(ctx, op, activity, day, data):
    if op == "daily":
        require(day <= datetime.now(EAT).date().isoformat(), "Choose today or a previous day.")
        return signoff(ctx, activity, day, data)
    if op == "opening":
        return start(ctx, day, data)
    require(
        not any(r.status == "Awaiting approval" for r in pool.requests(ctx, "opening")),
        "Resolve the pending opening balance first.",
    )
    cutoff, _ = pool.opening(ctx)
    require(
        day >= cutoff and day <= datetime.now(EAT).date().isoformat(),
        "Choose a date in the active settlement period.",
    )
    selected, value, fields = (fees if op == "fees" else settlement)(ctx, activity, day, data)
    require(
        all(r["day"] >= cutoff for r in selected),
        "Exclude activity already covered by the opening balance.",
    )
    baseline = dict(
        lines=selected,
        codes=[r["code"] for r in selected],
        days=sorted({r["day"] for r in selected}),
        collection=ctx.bill.collection_account,
    )
    if op == "settlement":
        baseline["gross"] = str(
            sum((money(r["amount"]) for r in selected if r["kind"] == "Payment"), ZERO)
        )
        baseline["deductions"] = str(
            -sum((money(r["amount"]) for r in selected if r["kind"] == "Fee"), ZERO)
        )
        baseline["net"] = str(money(baseline["gross"]) - money(baseline["deductions"]))
        totals, _ = pool.calculate(ctx, activity)
        baseline["retained"] = str(totals.remaining)
    return baseline, value, fields


def validate(ctx, op, doc, activity):
    base = json.loads(doc.baseline)
    day = str(doc.day)
    if op == "daily":
        view = summary(activity, day)
        require(
            view["revision"] == base["revision"]
            and (not view["exceptions"] or ctx.settings.allow_exceptions),
            "The day changed. Submit a fresh review.",
        )
    elif op == "opening":
        proof = authorized("File", doc.proof)
        require(
            proof.is_private
            and proof.attached_to_doctype == ctx.bill.doctype
            and proof.attached_to_name == ctx.bill.name
            and base["collection"] == ctx.bill.collection_account
            and ledger.balance(ctx, day) == money(doc.amount_kes),
            "Review the opening evidence again.",
        )
    else:
        index = {(r["kind"], r["code"]): r for r in activity}
        require(
            base["collection"] == ctx.bill.collection_account
            and all(index.get((r["kind"], r["code"])) == r for r in base["lines"]),
            "The approved source changed. Replace this proposal.",
        )
        if op == "settlement":
            ledger.destination(ctx.bill, doc.ledger)
        else:
            ledger.expense(ctx.bill, doc.ledger, doc.cost_center)


def signed(ctx, activity, day):
    if not ctx.summaries and not ctx.reviews:
        for review in pool.requests(ctx, "daily"):
            ctx.reviews.setdefault(str(review.day), []).append(review)
        for row in activity:
            ctx.summaries.setdefault(row["day"], []).append(row)
    revision = digest(day, ctx.summaries.get(day, []))
    reviews = ctx.reviews.get(day, [])
    for review in reviews:
        if json.loads(review.baseline)["revision"] == revision:
            return "Signed" if review.status == "Approved" else review.status
    return "Review required" if reviews else "Not signed"


def revision(ctx, activity):
    return digest(
        ctx.bill.name,
        ctx.bill.revision,
        ctx.settings.revision,
        activity,
        pool.opening_key(ctx),
        sorted(pool.claimed(ctx, "fees")),
        sorted(pool.claimed(ctx, "settlement")),
    )
