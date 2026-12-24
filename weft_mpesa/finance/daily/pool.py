"""Each outgoing statement line reduces availability once, even before approval."""

import json

from ...controls import DAILY
from ...policies.daily import ZERO, Pool
from ..accounting import money
from ..common import require
from .access import rows
from .ledger import balance


def requests(ctx, op):
    if op in ctx.requests:
        return ctx.requests[op]
    ctx.requests[op] = rows(
        ctx,
        DAILY[op],
        dict(company=ctx.bill.company, account=ctx.bill.name, status=["!=", "Declined"]),
        "name day status amount_kes transfer creation"
        if op == "settlement"
        else "name day status amount_kes baseline creation",
    )
    return ctx.requests[op]


def claimed(ctx, op, posted=False):
    # Explanatory receipts and deductions never become settlement claims.
    active = (row for row in requests(ctx, op) if not posted or row.status == "Posted")
    if op == "settlement":
        return {row.transfer for row in active}
    return {code for row in active for code in json.loads(row.baseline)["codes"]}


def opening(ctx):
    approved = [r for r in requests(ctx, "opening") if r.status == "Approved"]
    require(len(approved) <= 1, "Review the opening balance history.")
    return (str(approved[0].day), money(approved[0].amount_kes)) if approved else ("", ZERO)


def opening_key(ctx):
    return sorted((r.name, r.status) for r in requests(ctx, "opening"))


def calculate(ctx, activity, through=None):
    start, initial = opening(ctx)
    scoped = [r for r in activity if r["day"] >= start and (not through or r["day"] <= through)]
    credits = sum(
        (money(r["amount"]) for r in scoped if r["kind"] == "Payment" and r["eligible"]), ZERO
    )
    pending = ZERO
    debits = {"Fee": ZERO, "Transfer": ZERO}
    posted = claimed(ctx, "fees", True) | claimed(ctx, "settlement", True)
    others = ZERO
    for op in ("Weft Refund Request", "Weft Reversal"):
        for row in rows(
            ctx,
            op,
            dict(company=ctx.bill.company, account=ctx.bill.name, verification="Verified"),
            "amount_kes event_date outcome",
        ):
            if str(row.event_date) >= start and (not through or str(row.event_date) <= through):
                others += money(row.amount_kes)
                if not row.outcome:
                    pending += money(row.amount_kes)
    for row in scoped:
        if row["kind"] in debits and money(row["amount"]) < 0:
            amount = -money(row["amount"])
            debits[row["kind"]] += amount
            if row["code"] not in posted:
                pending += amount
    return Pool(initial, credits, debits["Fee"], debits["Transfer"], others), pending


def reconciles(ctx, activity, day):
    # A future receipt cannot fund an earlier transfer.
    historical, _ = calculate(ctx, activity, day)
    pool, pending = calculate(ctx, activity)
    return historical.remaining >= ZERO and pool.permits(balance(ctx), pending)
