"""Customer-facing receipt details and retry limits, independent of the gateway."""

from collections.abc import Mapping
from decimal import Decimal

CHANNELS = ("sms", "email", "whatsapp")
PENDING = ("Queued", "Accepted", "Unknown", "Failed")


def initial_states(policy: Mapping[str, object], companion: bool) -> dict[str, str]:
    """Build initial per-channel delivery states from company notification settings."""
    jobs = {key: "Queued" for key in CHANNELS if policy["notifications_" + key] == "On"}
    jobs.setdefault("sms", "Disabled")
    if companion:
        jobs["extension"] = "Queued"
    return jobs


def check_delay(states: Mapping[str, str], checks: int) -> int | None:
    """Keep confirmed failures prompt. Back off lookups without resending."""
    if "Failed" in states.values():
        return 5
    if any(value in ("Unknown", "Accepted") for value in states.values()):
        return min(60, 5 * 2 ** min(checks, 4))
    return None


def next_status(result: str, attempt: int) -> str:
    """Promote repeated channel failures to 'Retries exhausted' at the third attempt."""
    if result == "Failed" and attempt >= 3:
        return "Retries exhausted"
    return result


def message(
    company: str,
    amount: Decimal,
    reference: str,
    invoice: str | None,
    remaining: Decimal | None,
    credit: Decimal,
) -> str:
    """Format a plain-text payment confirmation summary for customer delivery channels."""
    body = f"{company} received KES {amount:,.2f}. Ref {reference}."
    if invoice:
        if remaining is None:
            raise ValueError("Missing invoice balance")
        body += f" Invoice {invoice}. Balance KES {remaining:,.2f}."
    if credit > 0:
        body += f" Credit KES {credit:,.2f}."
    return body
