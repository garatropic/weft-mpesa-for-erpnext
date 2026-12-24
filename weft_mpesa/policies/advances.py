"""KES advance capacity. Unbilled includes tax. Reserved excludes posted receipts."""

from dataclasses import dataclass
from decimal import Decimal


def _check(value: Decimal) -> None:
    if (
        not isinstance(value, Decimal)
        or not value.is_finite()
        or value < 0
        or value != value.quantize(Decimal("0.01"))
    ):
        raise ValueError("Invalid advance amount")


@dataclass(frozen=True)
class Balance:
    unbilled: Decimal
    posted: Decimal
    reserved: Decimal

    def __post_init__(self) -> None:
        for value in (self.unbilled, self.posted, self.reserved):
            _check(value)

    @property
    def available(self) -> Decimal:
        return max(Decimal(0), self.unbilled - self.posted - self.reserved)


def split(received: Decimal, available: Decimal) -> tuple[Decimal, Decimal]:
    _check(received)
    _check(available)
    applied = min(received, available)
    return applied, received - applied


def permits_prompt(amount: int, balance: Decimal, cap: int, partial: bool) -> bool:
    """Only whole KES can be requested on the phone."""
    return (
        type(amount) is int
        and 0 < amount <= min(balance, Decimal(cap))
        and (partial or amount == balance)
    )


def eligible_order(
    submitted: bool, currency: str, returned: bool, status: str, billed: Decimal
) -> bool:
    return (
        submitted
        and currency == "KES"
        and not returned
        and status not in ("Closed", "On Hold", "Cancelled", "Completed", "Stopped")
        and 0 <= billed < 100
    )
