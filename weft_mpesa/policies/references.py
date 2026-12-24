"""Pure pre-payment decisions. No decision constitutes evidence of receipt."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

CUSTOMER_PREFIX = "CUS"
INVOICE_PREFIX = "WIV"
STK_PREFIX = "WST"


def invoice_reference(identifier: str) -> bool:
    """Reserved prefixes belong to generated aliases, even when the name fits."""
    return valid_reference(identifier, 20) and not identifier.upper().startswith(
        (CUSTOMER_PREFIX, INVOICE_PREFIX, STK_PREFIX)
    )


def fits_prompt(reference: str) -> bool:
    """Return True if an alphanumeric reference fits within the 12-character STK limit."""
    return valid_reference(reference, 12)


@dataclass(frozen=True)
class Target:
    """Normalized customer or Sales Invoice candidate for pre-payment validation."""

    company: str
    reference: str
    customer: str
    invoice: str | None = None
    balance: Decimal = Decimal(0)
    submitted: bool = True
    currency: str = "KES"
    is_return: bool = False
    allowed: bool = True


@dataclass(frozen=True)
class Decision:
    """Pure pre-payment validation result (Accept action or categorized Rejection)."""

    reference: str
    action: str
    target: Target | None = None
    rejection: Literal["reference", "amount", "disabled"] | None = None


def valid_reference(reference: str, limit: int) -> bool:
    """Return True for non-empty ASCII alphanumeric references up to `limit` characters."""
    return (
        isinstance(reference, str)
        and 0 < len(reference) <= limit
        and reference.isascii()
        and reference.isalnum()
    )


def valid_amount(value: Decimal, cap: int) -> bool:
    """Return True for finite positive KES Decimals with at most 2 decimals up to `cap`."""
    return (
        isinstance(value, Decimal)
        and value.is_finite()
        and 0 < value <= cap
        and bool(re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", str(value)))
    )


def decide(
    company: str,
    reference: str,
    amount: Decimal,
    candidates: Sequence[Target],
    policy: Mapping[str, str | int],
    *,
    limit: int = 20,
) -> Decision:
    """Candidates must include all exact matches. Reject ambiguous or ineligible targets."""
    reject = Decision(reference, "Reject", rejection="reference")
    if policy["c2b"] != "Enabled":
        return Decision(reference, "Reject", rejection="disabled")
    if not valid_amount(amount, int(policy["max_kes"])):
        return Decision(reference, "Reject", rejection="amount")
    if not company or not valid_reference(reference, limit) or len(candidates) != 1:
        return reject
    target = candidates[0]
    if (
        target.reference != reference
        or target.company != company
        or not target.customer
        or not target.allowed
        or target.currency != "KES"
        or not target.submitted
        or target.is_return
    ):
        return reject
    if reference.startswith(CUSTOMER_PREFIX):
        mode = policy["customer_accounts"]
        if target.invoice is not None or mode not in ("Credit", "FIFO"):
            return reject
        return Decision(reference, str(mode), target)
    if (
        not target.invoice
        or not isinstance(target.balance, Decimal)
        or not target.balance.is_finite()
        or target.balance < 0
    ):
        return reject
    if target.balance == 0:
        return (
            Decision(reference, "Credit", target)
            if policy["settled_invoices"] == "Advance"
            else reject
        )
    if amount < target.balance and policy["partial_payments"] == "Reject":
        return Decision(reference, "Reject", rejection="amount")
    if amount > target.balance:
        return (
            Decision(reference, "Invoice plus credit", target)
            if policy["overpayments"] == "Credit"
            else Decision(reference, "Reject", rejection="amount")
        )
    return Decision(reference, "Invoice", target)


def decide_till(amount: Decimal, policy: Mapping[str, str | int]) -> Decision:
    """Buy Goods does not establish invoice intent, even if an alias is supplied."""
    if policy["c2b"] != "Enabled":
        return Decision("", "Reject", rejection="disabled")
    if not valid_amount(amount, int(policy["max_kes"])):
        return Decision("", "Reject", rejection="amount")
    return Decision("", "Review")
