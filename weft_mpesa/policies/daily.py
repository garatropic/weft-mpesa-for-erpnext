"""Exact KES decisions over normalized evidence. No statement can verify a receipt."""

from dataclasses import dataclass
from decimal import Decimal

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class Evidence:
    statement: Decimal | None
    receipt: Decimal | None
    candidates: int = 0
    conflict: bool = False
    linked: bool = False
    stk: bool = False
    conflicting_lines: bool = False


def classify(row: Evidence) -> tuple[str, str]:
    if row.conflicting_lines or row.candidates > 1:
        return "Ambiguous", "Investigate"
    if row.statement is not None and row.receipt is not None and row.statement != row.receipt:
        return "Amount discrepancy", "Investigate"
    if row.conflict:
        return "Ambiguous", "Investigate"
    if row.stk and row.receipt is None:
        return ("Unresolved STK" if row.statement is None else "Missing receipt"), "Verify STK"
    if row.statement is None:
        return "Missing statement", "Check statement"
    if row.receipt is None:
        return "Missing receipt", "Verify transaction"
    if row.linked:
        return "Matched", ""
    return "Matched", "Match Payment Entry" if row.candidates else "Review posting"


@dataclass(frozen=True)
class Pool:
    opening: Decimal
    collections: Decimal
    deductions: Decimal
    transfers: Decimal
    other_debits: Decimal

    @property
    def remaining(self) -> Decimal:
        return (
            self.opening + self.collections - self.deductions - self.transfers - self.other_debits
        )

    def permits(self, ledger: Decimal, unposted: Decimal) -> bool:
        # The chosen transfer already reduces remaining. Never debit it twice.
        return self.remaining >= ZERO and ledger >= unposted and ledger - unposted == self.remaining
