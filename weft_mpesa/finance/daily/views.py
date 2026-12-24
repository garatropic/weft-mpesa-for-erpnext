"""Permission-scoped daily read models shared by Desk and integrations."""

import json

import frappe

from ...controls import DAILY
from ...payment_replay import digest
from ..common import require
from . import ledger, pool, proposals, service
from .access import day_key, scope
from .evidence import current, summary


def view(account, day, *, external=False):
    """Build the daily reconciliation summary, cash pool breakdown, candidates and revision."""
    ctx = scope(account, external=external)
    day = day_key(day)
    activity = current(ctx)
    report = summary(activity, day)
    totals, _ = pool.calculate(ctx, activity)
    bill = ctx.bill
    report.update(
        breakdown={key: str(value) for key, value in vars(totals).items()},
        company=bill.company,
        account=bill.name,
        shortcode=bill.shortcode,
        signoff=proposals.signed(ctx, activity, day),
        balance=str(totals.remaining),
        banks=ledger.banks(bill),
        expense=bill.fee_account,
        center=bill.fee_center,
    )
    fees = pool.claimed(ctx, "fees")
    transfers = pool.claimed(ctx, "settlement")
    cutoff, _ = pool.opening(ctx)
    report["candidates"] = [
        r
        for r in activity
        if cutoff <= r["day"] <= day
        and r["eligible"]
        and (r["kind"] != "Transfer" or r["day"] == day)
        and (r["kind"] != "Transfer" or r["code"] not in transfers)
    ]
    report["candidates"] = [dict(r, claimed=r["code"] in fees) for r in report["candidates"]]
    report["revision"] = proposals.revision(ctx, activity)
    if not external:
        report["types"] = DAILY
        report["changes"] = []
        if report["signoff"] == "Review required":
            reviews = [
                r
                for r in pool.requests(ctx, "daily")
                if str(r.day) == day and r.status == "Approved"
            ]
            if reviews:
                old = json.loads(max(reviews, key=lambda r: r.creation).baseline)["items"]
                before = {(r["kind"], r["code"]): r for r in old}
                after = {(r["kind"], r["code"]): r for r in report["items"]}
                report["changes"] = [
                    k[1]
                    for k in sorted(before.keys() | after.keys())
                    if before.get(k) != after.get(k)
                ]
        report["work"] = [
            dict(kind=kind, name=r.name, status=r.status)
            for kind in DAILY.values()
            for r in frappe.get_list(
                kind,
                filters=dict(account=account, company=bill.company, day=day),
                fields=["name", "status"],
                limit_page_length=25,
            )
        ]
        report["review_policy"] = bill.daily_signoff or ctx.settings.daily_signoff
        report["can_sign"] = report["signoff"] in ("Not signed", "Review required") and (
            not report["exceptions"] or bool(ctx.settings.allow_exceptions)
        )
        report["can_open"] = not cutoff and not any(
            pool.requests(ctx, op) for op in ("opening", "fees", "settlement")
        )
    if external:
        for row in report["items"] + report["candidates"]:
            if row["kind"] == "STK":
                row["code"] = digest(account, row["code"])
            for key in ("run", "row", "transaction", "request", "entry", "receipt"):
                row.pop(key, None)
    return report


def status(account, operation, request_id):
    """Return status for a settlement or fee proposal created by the calling external user."""
    require(operation in ("fees", "settlement"), "Select a settlement or fee proposal.")
    ctx = scope(account, external=True)
    result = frappe.db.get_value(
        DAILY[operation],
        dict(
            name=request_id,
            company=ctx.bill.company,
            account=account,
            proposed_by=frappe.session.user,
        ),
        ["status", "detail", "amount_kes", "revision"],
        as_dict=True,
    )
    if not result:
        raise frappe.PermissionError
    return dict(result)


@frappe.whitelist(methods=["POST"])
def day_view(account: str, day: str) -> dict:
    """Desk endpoint returning the full daily reconciliation view for an account and Kenya date."""
    return view(account, day)


@frappe.whitelist(methods=["POST"])
def submit(
    account: str, operation: str, day: str, key: str, revision: str, data: dict | str
) -> dict:
    """Desk endpoint submitting a daily sign-off, opening balance, settlement or fee proposal."""
    from ..desk import payload

    return service.submit(account, operation, day, key, revision, payload(data))


@frappe.whitelist(methods=["POST"])
def state(operation: str, name: str) -> dict:
    """Desk endpoint returning permitted actions, auto-post flag and bank reconciliation progress."""
    ctx, doc = service.load(operation, name)
    result = dict(
        actions=service.actions(operation, doc),
        auto_post=operation in ("fees", "settlement")
        and not json.loads(doc.policy_snapshot)["manual"],
    )
    if (
        operation in ("fees", "settlement")
        and doc.entry
        and not ledger.consistent(ctx, doc, operation)
    ):
        result["warning"] = (
            "Check the cancelled or inconsistent accounting entry before reconciling."
        )
    elif operation == "settlement" and doc.entry:
        result["bank"] = ledger.progress(ctx, doc)
    return result


@frappe.whitelist(methods=["POST"])
def transition(operation: str, name: str, revision: int, action: str) -> None:
    """Desk endpoint applying an approval, withdrawal, posting or retry action on a daily record."""
    service.act(operation, name, revision, action)
