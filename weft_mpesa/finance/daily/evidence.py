"""Rebuild current outcomes independently of historical import results."""

from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

from frappe.utils import get_datetime, get_system_timezone

from ...payment_replay import digest
from ...policies.daily import Evidence, classify
from ...policies.reconciliation import EAT
from ...stk_recovery import OPEN
from ...transactions import REGISTER
from ..accounting import money
from .access import rows

INDEX = "Weft Statement Activity"


def kenya_day(value):
    return (
        get_datetime(value)
        .replace(tzinfo=ZoneInfo(get_system_timezone()))
        .astimezone(EAT)
        .date()
        .isoformat()
    )


def sources(ctx):
    bill = ctx.bill
    where = dict(company=bill.company, paybill=bill.name, environment=bill.environment)
    activity = rows(ctx, INDEX, where, "transaction_id kind amount_kes day conflict run row_index")
    payments = rows(
        ctx,
        REGISTER,
        where,
        "name transaction_id amount_kes first_seen provider_day receipt status",
    )
    return {r.transaction_id: r for r in activity}, {r.transaction_id: r for r in payments}


def entries(ctx, payments):
    """A submitted native receipt must match the collection ledger, code and amount."""
    bill = ctx.bill
    linked = {}
    candidates = defaultdict(list)
    receipts = [p.receipt for p in payments.values() if p.receipt]
    for offset in range(0, len(receipts), 500):
        for post in rows(
            ctx,
            "Weft Posting",
            dict(company=bill.company, receipt=["in", receipts[offset : offset + 500]]),
            "receipt entry",
        ):
            linked[post.receipt] = post.entry
    codes = list(payments)
    for offset in range(0, len(codes), 500):
        filters = dict(
            company=bill.company,
            docstatus=1,
            payment_type="Receive",
            paid_to=bill.collection_account,
            reference_no=["in", codes[offset : offset + 500]],
        )
        for pe in rows(ctx, "Payment Entry", filters, "name reference_no received_amount"):
            candidates[pe.reference_no.upper()].append(pe)
    return linked, candidates


def payment_row(code, line, payment, linked, candidates, stk):
    receipt = payment and payment.receipt
    amount = money(payment.amount_kes) if receipt else None
    statement = money(line.amount_kes) if line else None
    entry = linked.get(receipt)
    valid = any(r.name == entry and money(r.received_amount) == amount for r in candidates)
    conflict = bool(
        (line and line.conflict)
        or (payment and payment.status == "Conflict")
        or (entry and not valid)
    )
    facts = Evidence(
        statement, amount, len(candidates), conflict, valid, bool(stk), bool(line and line.conflict)
    )
    category, action = classify(facts)

    day = str(line.day) if line else str(payment.provider_day or kenya_day(payment.first_seen))
    return dict(
        day=day,
        code=code,
        kind="Payment",
        category=category,
        action=action,
        amount=line.amount_kes if line else payment.amount_kes,
        receipt_amount=str(amount) if receipt else None,
        difference=str(statement - amount)
        if statement is not None and amount is not None
        else None,
        provisional=not line and not payment.provider_day,
        receipt=receipt,
        entry=entry,
        transaction=payment and payment.name,
        request=stk,
        eligible=category == "Matched" and valid,
    )


def current(ctx):
    lines, payments = sources(ctx)
    linked, candidates = entries(ctx, payments)
    pending = rows(
        ctx,
        "Weft STK Request",
        dict(
            company=ctx.bill.company,
            account=ctx.bill.name,
            status=["in", [*OPEN, "Reported", "Conflict"]],
        ),
        "name transaction_id amount_kes creation",
    )
    prompts = {p.transaction_id: p.name for p in pending if p.transaction_id}
    result = []
    for code in sorted(lines.keys() | payments.keys()):
        line, payment = lines.get(code), payments.get(code)
        if line and line.kind != "Payment":
            ok = (
                not line.conflict
                and not payment
                and line.kind in ("Fee", "Transfer")
                and money(line.amount_kes) < 0
            )
            item = dict(
                day=str(line.day),
                code=code,
                kind=line.kind,
                amount=line.amount_kes,
                category=line.kind if ok else "Review activity",
                action="" if ok else "Investigate",
                eligible=ok,
            )
        else:
            item = payment_row(code, line, payment, linked, candidates[code], prompts.get(code))
        if line:
            item.update(run=line.run, row=line.row_index)
        result.append(item)
    for p in pending:
        if not p.transaction_id or (
            p.transaction_id not in lines and p.transaction_id not in payments
        ):
            result.append(
                dict(
                    day=kenya_day(p.creation),
                    code=p.name,
                    kind="STK",
                    category="Unresolved STK",
                    action="Verify STK",
                    request=p.name,
                    amount=p.amount_kes,
                    eligible=False,
                )
            )
    return sorted(result, key=lambda r: (r["day"], r["kind"], r["code"]))


def summary(activity, day):
    items = [r for r in activity if r["day"] == day]
    counts = Counter(r["category"] for r in items)
    totals = defaultdict(lambda: money(0))
    for row in items:
        totals[row["category"]] += money(row["amount"])
    return dict(
        day=day,
        revision=digest(day, items),
        counts=dict(counts),
        totals={k: str(v) for k, v in totals.items()},
        exceptions=sum(bool(r["action"]) for r in items),
        provisional=sum(bool(r.get("provisional")) for r in items),
        items=items,
    )
