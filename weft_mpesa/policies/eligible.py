"""Reserve verified money only once while native posting is outstanding."""

from dataclasses import dataclass
from decimal import Decimal

from .advances import Balance


@dataclass(frozen=True)
class Reservation:
    receipt: str
    amount: Decimal
    request: str = ""


def eligible(
    outstanding: Decimal,
    holds: tuple[Reservation, ...],
    *,
    request: str = "",
    requested: Decimal | None = None,
) -> Decimal:
    """The invoice and request are independent ceilings on the same tender."""
    if bool(request) != (requested is not None):
        raise ValueError("Incomplete request balance")
    seen: dict[str, Reservation] = {}
    for hold in holds:
        if not hold.receipt or seen.setdefault(hold.receipt, hold) != hold:
            raise ValueError("Conflicting reservation")
        Balance(hold.amount, Decimal(0), Decimal(0))
    zero = Decimal(0)
    held = sum((r.amount for r in seen.values()), zero)
    free = Balance(outstanding, zero, held).available
    if requested is None:
        return free
    earmarked = sum((r.amount for r in seen.values() if r.request == request), zero)
    return min(free, Balance(requested, zero, earmarked).available)
