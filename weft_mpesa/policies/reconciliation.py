"""Normalize scoped KES activity without inferring payment from a debit or a fee."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

EAT = ZoneInfo("Africa/Nairobi")
HEADER = "shortcode,code,date,type,amount_kes,reference"
LIMIT = 500


def event_allowed(day: date, instant: datetime) -> bool:
    """Portal activity may be reported through the current Kenyan calendar day."""
    if instant.tzinfo is None:
        raise ValueError("Expected a timezone-aware instant")
    return day <= instant.astimezone(EAT).date()


@dataclass(frozen=True, repr=False)
class Activity:
    """Normalized M-Pesa statement or Pull Transactions row in Africa/Nairobi time."""

    code: str
    date: datetime
    kind: str
    amount: Decimal
    reference: str
    confirmed: bool = False


def activity(
    code: str, date: str, kind: str, amount: str, reference: str, *, confirmed: bool = False
) -> Activity:
    """Validate and normalize a single statement or provider activity record."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", code) or not re.fullmatch(
        r"-?[0-9]{1,15}(?:\.[0-9]{1,2})?", amount
    ):
        raise ValueError
    value = Decimal(amount)
    if (
        not value
        or (kind == "Payment" and value < 0)
        or len(reference) > 120
        or not reference.isprintable()
        or reference.strip() != reference
    ):
        raise ValueError
    when = datetime.fromisoformat(date)
    if when.tzinfo is None:
        when = when.replace(tzinfo=EAT)
    return Activity(code.upper(), when.astimezone(EAT), kind, value, reference, confirmed)


def parse_statement(
    content: str, shortcode: str, start: date | None = None, end: date | None = None
) -> list[Activity]:
    """Parse a scoped UTF-8 statement CSV (up to 256 KB / 500 rows) into Activity items."""
    if len(content.encode()) > 256_000:
        raise ValueError("Split the file into smaller statements.")
    reader = csv.reader(io.StringIO(content.lstrip("\ufeff")), strict=True)
    if next(reader, None) != HEADER.split(","):
        raise ValueError("Use the column headings from the CSV template.")
    rows: list[Activity] = []
    errors: list[str] = []
    for fields in reader:
        if not fields:
            continue
        if len(rows) + len(errors) >= LIMIT:
            raise ValueError("Import up to 500 rows at a time.")
        reason = "expected six columns"
        try:
            scope, code, day, kind, amount, ref = fields
            reason = "wrong collection account"
            if scope != shortcode:
                raise ValueError
            reason = "unknown activity type"
            if kind not in ("Payment", "Fee", "Transfer", "Reversal", "Other"):
                raise ValueError
            reason = "invalid transaction ID, date, amount or reference"
            row = activity(code, day, kind, amount, ref)
            reason = "outside selected period"
            if (start and row.date.date() < start) or (end and row.date.date() > end):
                raise ValueError
            rows.append(row)
        except (ValueError, OverflowError):
            errors.append(f"Line {reader.line_num}: {reason}")
    if errors:
        raise ValueError("\n".join(errors))
    if not rows:
        raise ValueError("The statement contains no activity.")
    return rows


def window(end: datetime, last: datetime | None) -> tuple[datetime, bool]:
    """Compute the Pull Transactions start time (48h cap, 15m overlap) and gap flag."""
    floor = end - timedelta(hours=48)
    if not last or last.date() != end.date():
        return floor, bool(last and last < floor)
    return max(floor, min(last, end) - timedelta(minutes=15)), False


def outcome(status: str, *, duplicate: bool, has_entry: bool, reference: str, created: bool) -> str:
    """Map reconciliation row flags to the Desk display status."""
    if status == "Conflict":
        return "Conflict"
    if duplicate:
        return "Duplicate row"
    if has_entry:
        return "Check Payment Entry"
    if not reference:
        return "Missing reference"
    if status == "Verified":
        return "Matched receipt"
    return "New · verify" if created else "Awaiting verification"
