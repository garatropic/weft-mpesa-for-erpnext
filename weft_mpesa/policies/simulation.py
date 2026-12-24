"""Exercise enabled channels against invented balances without any provider or ledger I/O."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from .advances import Balance, eligible_order, permits_prompt, split
from .references import Target, decide, decide_till


@dataclass(frozen=True)
class Preview:
    """Synthetic allocation preview produced during sandbox activation checks."""

    action: str
    reference: str
    receipt: str
    amount: Decimal
    applied: Decimal
    remaining: Decimal | None
    credit: Decimal


def simulate(company: str, account_type: str, policy: Mapping[str, str | int]) -> list[Preview]:
    """Run offline C2B and STK policy simulations against synthetic KES amounts."""
    cap = int(policy["max_kes"])
    amount = Decimal(min(2000, cap))
    zero = Decimal(0)
    previews = []
    if policy["c2b"] == "Enabled":
        target = Target(company, "TEST001", "Test customer", "TEST-INV", amount)
        decision = (
            decide_till(amount, policy)
            if account_type == "Till"
            else decide(company, target.reference, amount, [target], policy)
        )
        if decision.action == "Invoice":
            previews.append(
                Preview(
                    "Invoice",
                    decision.reference,
                    "SIM0001",
                    amount,
                    amount,
                    target.balance - amount,
                    zero,
                )
            )
        elif decision.action == "Review":
            previews.append(
                Preview("Review", decision.reference, "SIM0001", amount, zero, None, zero)
            )
        else:
            raise ValueError("C2B simulation rejected")
    if policy["stk"] == "Enabled":
        partial = policy["partial_payments"] == "Accept"
        balance = Balance(amount * (2 if partial else 1), zero, zero)
        if not eligible_order(
            True, "KES", False, "To Deliver and Bill", zero
        ) or not permits_prompt(int(amount), balance.available, cap, partial):
            raise ValueError("STK simulation rejected")
        applied, credit = split(amount, balance.available)
        if applied != amount or credit:
            raise ValueError("Unexpected advance allocation")
        previews.append(
            Preview(
                "Advance",
                "WSTTEST001",
                "SIM0002",
                amount,
                applied,
                balance.available - applied,
                credit,
            )
        )
    if not previews:
        raise ValueError("Enable a channel")
    return previews
