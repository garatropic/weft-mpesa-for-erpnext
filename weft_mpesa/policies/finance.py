"""Amounts are exact KES. Credits already reflect completed native accounting."""

import re
from decimal import Decimal


def amount(value: object) -> Decimal:
    """Parse and validate a positive KES decimal string with up to two decimal places."""
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", value)
        or Decimal(value) <= 0
    ):
        raise ValueError("Enter a positive KES amount with up to two decimal places.")
    return Decimal(value)


def available(received: Decimal, committed: Decimal, credit: Decimal, held: Decimal) -> Decimal:
    """Compute refundable KES credit bounded by both receipt remainder and customer credit."""
    return max(Decimal(0), min(received - committed, credit - held))


def balances(
    before: dict[str, Decimal],
    after: dict[str, Decimal],
    outstanding: dict[str, Decimal],
    credit: Decimal,
) -> tuple[dict[str, Decimal], Decimal]:
    """Project post-reallocation invoice balances and remaining customer credit.

    Raises ValueError if allocations are unchanged or make any balance negative.
    """
    remaining = credit + sum(before.values()) - sum(after.values())
    expected = {
        name: current + before.get(name, Decimal(0)) - after.get(name, Decimal(0))
        for name, current in outstanding.items()
    }
    if remaining < 0 or any(v < 0 for v in expected.values()) or before == after:
        raise ValueError("Check the new allocation against available credit and invoice balances.")
    return expected, remaining
