"""Desk and scheduler boundary. Only complete pulls advance the history-derived cursor."""

import csv
import hashlib
import json
import re
from datetime import date, datetime, time, timedelta
from html import escape

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from weft_mpesa.environment import provisioned, selected

from .configuration import BILL, authorized, effective, settings_for
from .daraja.pull import fetch
from .paybill_setup import destinations, isolated
from .policies.reconciliation import EAT, outcome, parse_statement, window
from .receipt_records import append_record
from .routing import credentials_for
from .transactions import REGISTER, Payment, flag_conflict, record

RUN = "Weft Reconciliation"
PULLS = ["Scheduled", "Sync now"]


def _scope(name, lock=False):
    bill = authorized(BILL, name, lock=lock)
    bill.check_permission("write")
    authorized("Company", bill.company)
    if frappe.session.user != "Administrator" and "Accounts Manager" not in frappe.get_roles():
        raise frappe.PermissionError
    return bill, settings_for(bill.company, bill.environment, lock=lock)


def _latest(bill, **filters):
    rows = frappe.get_all(
        RUN,
        filters=dict(paybill=bill.name, company=bill.company, **filters),
        fields=["name", "creation", "status", "period_end", "exceptions", "discovered", "source"],
        order_by="period_end desc, creation desc"
        if filters.get("status") == "Completed"
        else "creation desc",
        limit_page_length=1,
    )
    return rows[0] if rows else None


def _blocked(bill, settings):
    if isolated() or not provisioned(bill):
        return _("Provider sync is unavailable for this site or account.")
    if bill.pending_review or settings.pending_review:
        return _("Resolve pending settings reviews first.")
    if not bill.consumer_key or not bill.consumer_secret:
        return _("Save the Daraja consumer key and secret first.")
    if effective(settings, bill)["c2b"] != "Enabled":
        return _("Enable C2B for this M-Pesa account first.")
    return ""


def summary(bill, settings):
    """Return latest sync run, Pull registration status and scheduler state for Desk."""
    latest = _latest(bill, source=["in", [*PULLS, "Statement"]])
    success = _latest(bill, source=["in", PULLS], status="Completed")
    registration = _latest(bill, source="Registration")
    return dict(
        latest=latest,
        last=success.period_end if success else None,
        blocked=_blocked(bill, settings),
        registration=registration.status if registration else None,
        manual=effective(settings, bill)["matching"] != "Daily",
        scheduler=not (frappe.conf.get("pause_scheduler") or frappe.conf.get("disable_scheduler")),
    )


def _time(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else ""


def _history(
    bill,
    source,
    items=None,
    discovered=0,
    start=None,
    end=None,
    failed=False,
    detail="",
    rejected=0,
    imported=None,
    key=None,
):
    key = key or frappe.generate_hash(length=20)
    items = items or []
    append_record(
        RUN,
        key,
        company=bill.company,
        paybill=bill.name,
        environment=bill.environment,
        shortcode=bill.shortcode,
        source=source,
        recorded_at=now_datetime(),
        initiated_by=frappe.session.user,
        status="Failed" if failed else "Completed",
        detail=detail,
        period_start=_time(start),
        period_end=_time(end),
        checked=len(items),
        discovered=discovered,
        imported=imported if imported is not None else discovered,
        skipped=len(items) - imported
        if imported is not None
        else sum(item["kind"] == "Payment" for item in items) - discovered,
        rejected_rows=rejected,
        exceptions=sum(i["outcome"] not in ("Matched receipt", "Duplicate row") for i in items),
    )
    if items:
        _write_activity(key, items)
    return key


def _write_activity(key, items):
    """Write the normalized, escaped activity in order in the parent transaction.

    These append-only history rows have no controller hooks. The account and
    any linked ERPNext entries have already been scoped by the caller.
    """
    fields = [
        "transaction_id",
        "kind",
        "amount_kes",
        "outcome",
        "payment_reference",
        "activity_time",
        "payment",
        "entry",
    ]
    timestamp = now_datetime()
    user = frappe.session.user
    frappe.db.bulk_insert(
        "Weft Reconciliation Item",
        [
            "name",
            "parent",
            "parenttype",
            "parentfield",
            "idx",
            "creation",
            "modified",
            "owner",
            "modified_by",
            *fields,
        ],
        [
            (
                frappe.generate_hash(length=20),
                key,
                RUN,
                "items",
                idx,
                timestamp,
                timestamp,
                user,
                user,
                *(item.get(field) for field in fields),
            )
            for idx, item in enumerate(items, start=1)
        ],
    )


def _entries(bill, rows):
    codes = {row.code for row in rows if row.kind == "Payment"}
    if not codes:
        return {}
    entries = {}
    for entry in frappe.get_list(
        "Payment Entry",
        filters={"company": bill.company, "docstatus": 1, "reference_no": ["in", list(codes)]},
        fields=["name", "reference_no"],
        limit_page_length=1001,
    ):
        entries.setdefault(entry.reference_no.upper(), []).append(entry.name)
    if sum(len(group) for group in entries.values()) > 1000:
        frappe.throw(_("Too many Payment Entry candidates. Split the statement."))
    return entries


def _activity_digest(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _index_statement(bill, rows, run):
    """Index a validated file once under the account lock, preserving run-level evidence."""
    kind = "Weft Statement Activity"
    keys = {row.code: _activity_digest(bill.name, row.code) for row in rows}
    known = dict(
        frappe.db.get_values(
            kind,
            {"name": ["in", list(keys.values())]},
            ["name", "digest"],
            for_update=True,
            order_by=None,
        )
    )
    results = []
    additions = []
    conflicts = set()
    timestamp = now_datetime()
    user = frappe.session.user
    for idx, row in enumerate(rows, 1):
        key = keys[row.code]
        digest = _activity_digest(
            row.kind, row.date.isoformat(), format(row.amount, ".2f"), row.reference
        )
        if key in known:
            if known[key] != digest:
                conflicts.add(key)
            results.append("Duplicate row" if known[key] == digest else "Conflict")
            continue
        known[key] = digest
        additions.append(
            (
                key,
                bill.company,
                bill.name,
                row.code,
                digest,
                row.date.date(),
                row.kind,
                format(row.amount, ".2f"),
                bill.environment,
                run,
                idx,
                timestamp,
                timestamp,
                user,
                user,
            )
        )
        results.append("Review activity")
    if additions:
        frappe.db.bulk_insert(
            kind,
            [
                "name",
                "company",
                "paybill",
                "transaction_id",
                "digest",
                "day",
                "kind",
                "amount_kes",
                "environment",
                "run",
                "row_index",
                "creation",
                "modified",
                "owner",
                "modified_by",
            ],
            additions,
        )
    if conflicts:
        frappe.db.set_value(kind, {"name": ["in", list(conflicts)]}, "conflict", 1)
    return results


def _replay_statuses(bill, rows, indexed):
    """An identical prior statement already merged its observations into the register.

    Read current verification states together while holding the account lock.
    Never skip the merge for a new observation or a missing register row.
    """
    codes = [
        row.code
        for row, result in zip(rows, indexed, strict=True)
        if row.kind == "Payment" and result == "Duplicate row"
    ]
    if not codes:
        return {}
    return dict(
        frappe.db.get_values(
            REGISTER,
            dict(
                company=bill.company,
                paybill=bill.name,
                environment=bill.environment,
                shortcode=bill.shortcode,
                transaction_id=["in", codes],
            ),
            ["transaction_id", "status"],
            for_update=True,
            order_by=None,
        )
    )


def _match(bill, rows, source, **period):
    entries = _entries(bill, rows)
    items = []
    imported = 0
    discovered = 0
    seen = set()
    run = frappe.generate_hash(length=20)
    indexed = _index_statement(bill, rows, run) if source == "Statement" else []
    replays = _replay_statuses(bill, rows, indexed) if indexed else {}
    for index, row in enumerate(rows):
        item = dict(
            transaction_id=row.code,
            kind=row.kind,
            amount_kes=format(row.amount, ".2f"),
            payment_reference=escape(row.reference, quote=False),
            activity_time=_time(row.date),
            outcome="Review activity",
        )
        items.append(item)
        if source == "Statement":
            result = indexed[index]
            if result == "Conflict":
                flag_conflict(bill.environment, bill.shortcode, row.code)
                replays[row.code] = "Conflict"
                item["outcome"] = result
                continue
            if row.kind != "Payment":
                item["outcome"] = result
                imported += int(result == "Review activity")
                continue
        if row.kind != "Payment":
            continue
        payment = Payment(
            bill.company,
            bill.name,
            bill.environment,
            bill.shortcode,
            row.code,
            item["amount_kes"],
            row.reference,
            "Statement" if source == "Statement" else "Pull",
        )
        if source in PULLS and row.confirmed and payment.environment == selected():
            from .evidence_match import observe

            observe(payment)
        if indexed and indexed[index] == "Duplicate row" and row.code in replays:
            created, status = False, replays[row.code]
        else:
            created, status = record(
                payment, provider_day=row.date.date() if source in PULLS and row.confirmed else None
            )
            if indexed:
                replays[row.code] = status
        discovered += int(created)
        item["payment"] = payment.name
        candidates = entries.get(row.code, [])
        if len(candidates) == 1:
            item["entry"] = candidates[0]
        item["outcome"] = outcome(
            status,
            duplicate=row.code in seen,
            has_entry=bool(candidates),
            reference=row.reference if bill.account_type == "Paybill" else "",
            created=created,
        )
        if bill.account_type == "Till" and item["outcome"] == "Missing reference":
            item["outcome"] = "Match Till payment"
        seen.add(row.code)
    return _history(
        bill,
        source,
        items,
        discovered,
        imported=imported + discovered if source == "Statement" else None,
        key=run,
        **period,
    )


@frappe.whitelist(methods=["POST"])
def import_statement(name: str, content: str, start: str = "", end: str = "") -> str:
    bill, _settings = _scope(name, True)
    try:
        first = date.fromisoformat(start) if start else None
        last = date.fromisoformat(end) if end else None
        if bool(first) != bool(last) or (first and last and first > last):
            raise ValueError
    except ValueError:
        frappe.throw(_("Select a valid statement period."))
    try:
        rows = parse_statement(content, bill.shortcode, first, last)
    except (ValueError, csv.Error, OverflowError) as exc:
        message = str(exc) if type(exc) is ValueError else "Invalid CSV format."
        # The entire batch is rejected. Keep only counts and safe diagnostics.
        rejected = (
            sum(bool(line.strip()) for line in content.splitlines()[1:])
            if len(content) <= 256000
            else 0
        )
        return _history(
            bill,
            "Statement",
            failed=True,
            detail=_(message),
            rejected=rejected,
            start=datetime.combine(first, time.min) if first else None,
            end=datetime.combine(last, time(23, 59, 59)) if last else None,
        )
    dates = [r.date for r in rows]
    return _match(
        bill,
        rows,
        "Statement",
        start=datetime.combine(first, time.min) if first else min(dates),
        end=datetime.combine(last, time(23, 59, 59)) if last else max(dates),
    )


@frappe.whitelist(methods=["POST"])
def register_pull(name: str, number: str, revision: int) -> str:
    """Enroll a sandbox M-Pesa shortcode for Daraja Pull Transactions using its nominated number."""
    bill, settings = _scope(name, True)
    url = destinations(bill).get("confirmation")
    if (
        _blocked(bill, settings)
        or not url
        or bill.revision != revision
        or not re.fullmatch(r"(?:254|0)[17][0-9]{8}", number)
    ):
        frappe.throw(
            _(
                "Check the saved M-Pesa account, public confirmation URL and nominated Kenyan mobile number."
            )
        )
    result = fetch(credentials_for(name, include_passkey=False), number=number, url=url)
    return _history(
        bill,
        "Registration",
        failed=result is None,
        detail=_("Unconfirmed. Check registration with Safaricom before retrying.")
        if result is None
        else _("Registered or already enrolled. Use Sync now to check access."),
    )


def _due(bill, settings):
    if not bill.auto_sync or effective(settings, bill)["matching"] != "Daily":
        return False
    recent = _latest(bill, source=["in", PULLS])
    return (
        not recent
        or get_datetime(recent.creation) + timedelta(minutes=int(bill.sync_interval or 15))
        <= now_datetime()
    )


def _sync(name, scheduled, *, retry_only=False, expected=None):
    """Serialize manual, bulk and scheduled provider calls without holding SQL locks."""
    from .payment_replay import digest

    lock = frappe.cache.lock("weft-pull-" + digest(frappe.local.site, name), timeout=300)
    if not lock.acquire(blocking=False):
        if scheduled:
            return None
        frappe.throw(_("This account is already syncing. Check its history."))
    try:
        return _pull(name, scheduled, retry_only, expected)
    finally:
        if lock.owned():
            lock.release()


def _pull(name, scheduled, retry_only, expected):
    bill, settings = _scope(name)
    if expected and list(expected) != [bill.revision, settings.revision]:
        frappe.throw(_("The account or company settings changed. Review the sync again."))
    if retry_only:
        latest = _latest(bill, source=["in", PULLS])
        if not latest or latest.status != "Failed":
            return None
    reason = _blocked(bill, settings)
    if scheduled and (reason or not _due(bill, settings)):
        return None
    if reason:
        frappe.throw(reason)
    source = "Scheduled" if scheduled else "Sync now"
    previous = _latest(bill, source=["in", PULLS], status="Completed")
    last = datetime.fromisoformat(previous.period_end).replace(tzinfo=EAT) if previous else None
    end = datetime.now(EAT).replace(microsecond=0)
    start, gap = window(end, last)
    rows = fetch(credentials_for(name, include_passkey=False), start, end)
    current, policy = _scope(name, True)
    if (
        current.revision != bill.revision
        or policy.revision != settings.revision
        or _blocked(current, policy)
    ):
        return _history(
            current,
            source,
            start=start,
            end=end,
            failed=True,
            detail=_("Settings changed. Sync again."),
        )
    if rows is None:
        return _history(
            current,
            source,
            start=start,
            end=end,
            failed=True,
            detail=_(
                "Safaricom did not return a complete transaction list. Check Pull enrollment and the collection number. No sync progress was saved. Import a statement to cover this period."
            ),
        )
    return _match(
        current,
        rows,
        source,
        start=start,
        end=end,
        detail=_("Gap before this window. Import a statement for the missing period.")
        if gap
        else "",
    )


@frappe.whitelist(methods=["POST"])
def sync_now(name: str) -> str:
    """Trigger an immediate Pull Transactions sync for an M-Pesa account."""
    return _sync(name, False)


def scheduled_sync(name):
    """Background worker entrypoint for periodic Pull Transactions synchronization."""
    if not isolated():
        _sync(name, True)


def dispatch():
    """Scheduler hook enqueuing periodic Pull Transactions syncs for auto-sync accounts."""
    if isolated():
        return
    for name in frappe.get_all(
        BILL, filters={"auto_sync": 1, "environment": selected()}, pluck="name"
    ):
        frappe.enqueue(
            "weft_mpesa.reconciliation.scheduled_sync",
            name=name,
            job_id=f"weft-pull-{name}",
            deduplicate=True,
        )
