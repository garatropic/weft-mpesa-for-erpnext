"""Compare normalized claims against independent evidence obtained by a trusted adapter."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from .client import Environment


class Verdict(Enum):
    """Outcome of comparing a reported payment claim against independent provider evidence."""

    INCONCLUSIVE = "inconclusive"
    CONFLICT = "conflict"
    VERIFIED = "verified"


@dataclass(frozen=True, repr=False)
class Receipt:
    """Validated, scoped M-Pesa receipt identity and amount for evidence comparison."""

    environment: Environment
    transaction: str
    shortcode: str
    amount: Decimal
    reference: str

    def __post_init__(self) -> None:
        if self.environment not in ("sandbox", "production") or not all(
            isinstance(x, str) and x and x.strip() == x for x in (self.transaction, self.shortcode)
        ):
            raise ValueError("Invalid receipt identity")
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,120}", self.transaction) or not re.fullmatch(
            r"[0-9]{5,7}", self.shortcode
        ):
            raise ValueError("Invalid provider identity")
        if (
            not isinstance(self.reference, str)
            or len(self.reference) > 120
            or not self.reference.isprintable()
        ):
            raise ValueError("Invalid reference")
        if (
            not isinstance(self.amount, Decimal)
            or not self.amount.is_finite()
            or self.amount <= 0
            or not re.fullmatch(r"[0-9]{1,15}(?:\.[0-9]{1,2})?", str(self.amount))
        ):
            raise ValueError("Invalid KES amount")


Lookup = Callable[[Environment, str, str], Receipt | None]


def compare(claim: Receipt, *, lookup: Lookup | None = None) -> Verdict:
    """A trusted adapter must independently look up a final receipt by scoped identity."""
    if lookup is None:
        return Verdict.INCONCLUSIVE
    independent = lookup(claim.environment, claim.shortcode, claim.transaction)
    if independent is None or independent is claim:
        return Verdict.INCONCLUSIVE
    return Verdict.VERIFIED if claim == independent else Verdict.CONFLICT
