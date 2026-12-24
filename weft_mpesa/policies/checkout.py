"""Amounts in KES. A receipt is held by one sale even when it exceeds the balance."""

import hmac
from decimal import Decimal


def split(received: Decimal, remaining: Decimal) -> tuple[Decimal, Decimal]:
    for value in (received, remaining):
        if (
            not isinstance(value, Decimal)
            or not value.is_finite()
            or value <= 0
            or value != value.quantize(Decimal(".01"))
        ):
            raise ValueError("Invalid amount")
    applied = min(received, remaining)
    return applied, received - applied


def confirmation(expected: str, supplied: str, *, partial: bool, matches: int) -> bool:
    if not supplied or not supplied.isascii() or not expected.isascii():
        return False
    token = supplied.strip().upper()
    if partial and len(token) == 4 and matches == 1:
        return hmac.compare_digest(expected[-4:].upper(), token)
    return hmac.compare_digest(expected.upper(), token)


def approval_mode(company: str, override: str | None) -> str:
    return override or company


def retry_delay(attempt: int, limit: int) -> int | None:
    """Minutes before the next transient retry, capped at one hour."""
    return min(60, 2 ** (attempt - 1)) if 1 <= attempt <= min(limit, 10) else None
