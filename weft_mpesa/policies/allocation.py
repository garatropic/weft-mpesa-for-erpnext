"""Plan a verified KES receipt against a complete, current invoice snapshot."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .references import valid_amount

MAX_KES = 999_999_999_999_999


@dataclass(frozen=True)
class Scope:
    """Company, customer, M-Pesa account and currency boundary for allocation."""

    company: str
    customer: str
    account: str
    currency: str = "KES"


@dataclass(frozen=True)
class Invoice:
    """Point-in-time snapshot of a candidate Sales Invoice for allocation."""

    name: str
    scope: Scope
    outstanding: Decimal
    posting: date
    due: date | None = None
    submitted: bool = True
    is_return: bool = False
    allowed: bool = True


@dataclass(frozen=True)
class Plan:
    """Pure allocation decision specifying invoice application, credit or review hold."""

    unallocated: Decimal
    invoice: str | None = None
    applied: Decimal = Decimal(0)
    remaining: Decimal | None = None
    candidates: tuple[str, ...] = ()
    review: str | None = None


def _eligible(scope: Scope, invoices: Sequence[Invoice]) -> dict[str, Invoice]:
    rows = {}
    for row in invoices:
        if row.scope != scope or not row.allowed or not row.submitted or row.is_return:
            continue
        if not isinstance(row.outstanding, Decimal) or not row.outstanding.is_finite():
            raise ValueError("Invalid balance")
        if row.outstanding <= 0:
            continue
        if not row.name or row.name in rows or not valid_amount(row.outstanding, MAX_KES):
            raise ValueError("Invalid invoice snapshot")
        rows[row.name] = row
    return rows


def allocate(
    amount: Decimal,
    scope: Scope,
    invoices: Sequence[Invoice],
    policy: Mapping[str, str | int],
    *,
    explicit_invoice: str | None = None,
) -> Plan:
    """Pass the resolved invoice ID for an explicit reference. Never fall back to FIFO."""
    if (
        not valid_amount(amount, MAX_KES)
        or scope.currency != "KES"
        or not all((scope.company, scope.customer, scope.account))
    ):
        raise ValueError("Invalid receipt scope or amount")
    rows = _eligible(scope, invoices)
    if explicit_invoice is not None:
        if explicit_invoice not in rows:
            return Plan(amount, review="Invoice no longer eligible")
        row = rows[explicit_invoice]
    else:
        mode = policy["customer_accounts"]
        if mode == "Disabled":
            return Plan(amount, review="Customer references disabled")
        if mode == "Credit" or not rows:
            return Plan(amount)
        if mode != "FIFO":
            raise ValueError("Unknown customer policy")
        by_due = policy["fifo_order"] == "Due date"
        ordered = sorted(
            rows.values(), key=lambda r: ((r.due or date.max) if by_due else r.posting, r.name)
        )
        if len(ordered) > 1:
            return Plan(amount, candidates=tuple(r.name for r in ordered), review="Choose invoices")
        row = ordered[0]
    if policy["posting"] == "Review first":
        return Plan(amount, candidates=(row.name,), review="Posting approval required")
    applied = min(amount, row.outstanding)
    return Plan(amount - applied, row.name, applied, row.outstanding - applied)
