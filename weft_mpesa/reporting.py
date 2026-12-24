"""Scoped, bounded queries shared by native reports, dashboards and scheduled mail."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import get_system_timezone

from .configuration import BILL
from .finance.common import require
from .finance.daily.evidence import kenya_day
from .operations import accounts
from .policies.reconciliation import EAT

REPORTS = (
    "M-Pesa Collections Summary",
    "Customer Payment Summary",
    "STK Push Performance",
    "Unallocated Payments",
    "Settlement Summary",
)
LIMIT = 5000


def rows(kind, filters, fields):
    data = frappe.get_list(
        kind,
        filters=filters,
        fields=fields.split(),
        limit_page_length=LIMIT + 1,
        order_by="creation desc",
    )
    require(len(data) <= LIMIT, "Narrow the date range or select an account.")
    return data


def period(filters):
    now = datetime.now(EAT).date()
    first = date.fromisoformat(str(filters.get("from_date") or now))
    last = date.fromisoformat(str(filters.get("to_date") or now))
    require(first <= last and (last - first).days <= 365, "Choose a period of up to one year.")

    def start(day):
        return (
            datetime.combine(day, time.min, EAT)
            .astimezone(ZoneInfo(get_system_timezone()))
            .replace(tzinfo=None)
        )

    return (
        first,
        last,
        ["between", [start(first), start(last + timedelta(days=1)) - timedelta(microseconds=1)]],
    )


def _ledger(company, receipts):
    posts = rows(
        "Weft Posting",
        dict(company=company, receipt=["in", receipts]),
        "receipt status customer allocated credit entry",
    )
    names = [p.entry for p in posts if p.entry]
    entries = (
        rows(
            "Payment Entry",
            dict(company=company, name=["in", names], docstatus=1),
            "name party unallocated_amount total_allocated_amount",
        )
        if names
        else []
    )
    return {p.receipt: p for p in posts}, {r.name: r for r in entries}


def unallocated(row):
    return row["status"] != "POS settled" and (not row["entry"] or bool(row["credit"]))


def receipts(index, where):
    records = rows("Weft Verified Receipt", where, "name creation paybill amount_kes")
    if not records:
        return []
    ids = [r.name for r in records]
    posts, entries = _ledger(where["company"], ids)
    sources = (
        rows(
            "Weft M-Pesa Transaction",
            dict(company=where["company"], paybill=where["paybill"], receipt=["in", ids]),
            "receipt sources",
        )
        if index == 0
        else []
    )
    channels = {r.receipt: r.sources for r in sources}
    today = datetime.now(EAT).date()
    result = []
    for r in records:
        post = posts.get(r.name) or frappe._dict()
        entry = entries.get(post.entry)
        if index == 1 and not entry:
            continue
        day = kenya_day(r.creation)
        result.append(
            dict(
                account=r.paybill,
                day=day,
                receipt=r.name,
                amount=Decimal(r.amount_kes),
                status=post.status or "Awaiting match",
                channel=channels.get(r.name),
                customer=entry.party if entry else None,
                entry=entry.name if entry else None,
                allocated=entry.total_allocated_amount if entry else None,
                credit=entry.unallocated_amount if entry else None,
                age=(today - date.fromisoformat(day)).days,
            )
        )
    return [row for row in result if unallocated(row)] if index == 3 else result


def deposits(company, transfers):
    """Read child amounts only for accessible submitted vouchers and matching bank accounts."""
    names = [r.entry for r in transfers if r.entry]
    if not transfers:
        return {}
    require(bool(names), "Check the settlement vouchers.")
    entries = {
        r.name: r.paid_to
        for r in rows(
            "Payment Entry", dict(company=company, docstatus=1, name=["in", names]), "name paid_to"
        )
    }
    valid = {r.entry for r in transfers if r.entry and entries.get(r.entry) == r.ledger}
    require(len(valid) == len(transfers), "Check submitted settlement vouchers and bank accounts.")
    lines = frappe.db.get_values(
        "Bank Transaction Payments",
        dict(
            payment_document="Payment Entry",
            payment_entry=["in", list(valid)],
            parenttype="Bank Transaction",
            docstatus=1,
        ),
        ["parent", "payment_entry", "allocated_amount"],
        as_dict=True,
        limit=LIMIT + 1,
    )
    require(len(lines) <= LIMIT, "Narrow the date range or select an account.")
    if not lines:
        return {}
    txs = rows(
        "Bank Transaction",
        dict(company=company, docstatus=1, name=["in", [r.parent for r in lines]]),
        "name deposit bank_account",
    )
    require(
        len(txs) == len({r.parent for r in lines}), "Check access to the linked bank transactions."
    )
    ledgers = {
        r.name: r.account
        for r in rows(
            "Bank Account",
            dict(company=company, name=["in", [r.bank_account for r in txs]]),
            "name account",
        )
    }
    banks = {r.name: ledgers.get(r.bank_account) for r in txs if r.deposit}
    totals = defaultdict(Decimal)
    for line in lines:
        require(
            banks.get(line.parent) == entries[line.payment_entry],
            "Check the settlement bank account.",
        )
        totals[line.payment_entry] += Decimal(str(line.allocated_amount))
    return totals


def settlements(company, scope, first, last):
    where = {"company": company, "account": scope, "day": ["between", [first, last]]}
    result = []
    for kind, label in (("Weft Settlement", "Transfer"), ("Weft Fee Proposal", "Fee")):
        transfer = label == "Transfer"
        records = rows(
            kind,
            dict(where, status="Posted"),
            "name account day status amount_kes entry" + (" ledger" if transfer else ""),
        )
        if not transfer and records:
            journals = rows(
                "Journal Entry",
                dict(
                    company=company, docstatus=1, name=["in", [r.entry for r in records if r.entry]]
                ),
                "name",
            )
            require(len(journals) == len(records), "Check submitted fee vouchers.")
        totals = deposits(company, records) if transfer else {}
        for r in records:
            allocated = totals.get(r.entry, Decimal(0)) if transfer else None
            result.append(
                dict(
                    account=r.account,
                    day=r.day,
                    status=r.status,
                    kind=label,
                    amount=-Decimal(r.amount_kes),
                    bank_allocated=allocated,
                    outstanding=Decimal(r.amount_kes) - allocated if transfer else None,
                    voucher=r.entry,
                    source=kind,
                    record=r.name,
                )
            )
    for kind in ("Weft Refund Request", "Weft Reversal"):
        adjustments = rows(
            kind,
            dict(
                company=company,
                account=scope,
                event_date=where["day"],
                verification="Verified",
                status="Completed",
            ),
            "name account event_date status amount_kes outcome",
        )
        if adjustments:
            payments = rows(
                "Payment Entry",
                dict(
                    company=company,
                    docstatus=1,
                    payment_type="Pay",
                    name=["in", [r.outcome for r in adjustments if r.outcome]],
                ),
                "name",
            )
            require(
                len(payments) == len(adjustments), "Check submitted refund and reversal vouchers."
            )
        for r in adjustments:
            result.append(
                dict(
                    account=r.account,
                    day=r.event_date,
                    status=r.status,
                    kind=kind,
                    amount=-Decimal(r.amount_kes),
                    voucher=r.outcome,
                    source=kind,
                    record=r.name,
                )
            )
    return result


def data(index, filters):
    return _data(index, scope_for(filters))


def scope_for(filters):
    company = filters.get("company")
    require(isinstance(company, str) and company, "Select a company.")
    require(
        all(
            filters.get(key) is None or isinstance(filters.get(key), str)
            for key in ("account", "branch")
        ),
        "Select one account or branch.",
    )
    permitted = accounts(company, filters.get("account"), filters.get("branch"), limit=501)
    require(len(permitted) <= 500, "Select a branch or account.")
    first, last, window = period(filters)
    branches = {r.name: r.branch for r in permitted}
    return company, first, last, window, branches


def _data(index, context):
    company, first, last, window, branches = context
    if not branches:
        return []
    scope = ["in", list(branches)]
    if index == 2:
        result = [
            dict(
                day=kenya_day(r.creation),
                account=r.account,
                prompt=r.name,
                status=r.status,
                amount=Decimal(r.amount_kes),
            )
            for r in rows(
                "Weft STK Request",
                dict(company=company, account=scope, creation=window),
                "name account status creation amount_kes",
            )
        ]
    else:
        where = dict(company=company, paybill=scope, creation=window)
        if index == 4:
            result = settlements(company, scope, first, last)
            result.extend(
                dict(
                    day=kenya_day(r.creation),
                    account=r.paybill,
                    kind="Gross receipt",
                    amount=Decimal(r.amount_kes),
                    status="Verified",
                    source="Weft Verified Receipt",
                    record=r.name,
                )
                for r in rows("Weft Verified Receipt", where, "creation paybill name amount_kes")
            )
        else:
            result = receipts(index, where)
    for r in result:
        r["branch"] = branches[r["account"]]
    return result


def columns(index):
    links = {
        "account": BILL,
        "customer": "Customer",
        "receipt": "Weft Verified Receipt",
        "entry": "Payment Entry",
        "prompt": "Weft STK Request",
    }
    cols = []
    extras = [
        "receipt channel",
        "customer receipt entry allocated credit",
        "prompt",
        "receipt customer credit age",
        "kind source record voucher bank_allocated outstanding",
    ][index]
    for key in ("day account branch status amount " + extras).split():
        fieldtype = "Data"
        if key in links:
            fieldtype = "Link"
        if key in ("amount", "allocated", "credit", "bank_allocated", "outstanding"):
            fieldtype = "Currency"
        if key == "day":
            fieldtype = "Date"
        if key == "age":
            fieldtype = "Int"
        if key == "record":
            fieldtype = "Dynamic Link"
        label = {"age": "Age (days)", "credit": "Unapplied credit", "channel": "Sources"}.get(
            key, key.replace("_", " ").title()
        )
        cols.append(
            dict(
                label=_(label),
                fieldname=key,
                fieldtype=fieldtype,
                options="source" if key == "record" else links.get(key),
                width=150,
            )
        )
    return cols


def execute(index, filters):
    records = data(index, filters or {})
    return columns(index), records


@frappe.whitelist(methods=["GET"])
def analytics(company: str, from_date: str, to_date: str, account: str = "") -> dict:
    filters = dict(company=company, from_date=from_date, to_date=to_date, account=account)
    context = scope_for(filters)
    collections = _data(0, context)
    attempts = _data(2, context)
    days = defaultdict(Decimal)
    branches = defaultdict(Decimal)
    for row in collections:
        days[row["day"]] += row["amount"]
        branches[row["branch"] or _("Unassigned")] += row["amount"]
    return dict(
        total=str(sum(days.values())),
        days=dict(days),
        branches=dict(branches),
        success=sum(r["status"] in ("Paid", "Verified") for r in attempts),
        attempts=len(attempts),
        exceptions=sum(unallocated(r) for r in collections),
    )
