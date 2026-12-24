"""Optional integrations may propose operations and follow their own requests."""

import frappe

from ...finance import service


@frappe.whitelist(methods=["POST"])
def propose_match(receipt: str, entry: str, reason: str, key: str) -> dict:
    """Propose linking an existing Payment Entry to a verified receipt in review."""
    return service.submit("matching", key, receipt, dict(entry=entry, reason=reason), True)


@frappe.whitelist(methods=["POST"])
def request_reallocation(receipt: str, targets: dict, revision: str, reason: str, key: str) -> dict:
    """Request reallocation of a posted receipt across invoices, guarded by entry revision."""
    return service.submit(
        "reallocation", key, receipt, dict(targets=targets, revision=revision, reason=reason), True
    )


@frappe.whitelist(methods=["POST"])
def request_refund(
    receipt: str,
    amount: str,
    destination: str,
    evidence: str,
    reason: str,
    key: str,
    credit_note: str = "",
    alternate: int = 0,
) -> dict:
    """Reserve available customer credit for a full or partial refund proposal.

    Never initiates an outbound transfer; staff verify and post in Desk.
    """
    return service.submit(
        "refund",
        key,
        receipt,
        dict(
            amount=amount,
            destination=destination,
            evidence=evidence,
            reason=reason,
            credit_note=credit_note,
            alternate=alternate,
        ),
        True,
    )


@frappe.whitelist(methods=["POST"])
def report_reversal(
    account: str, original: str, code: str, event_date: str, amount: str, reason: str, key: str
) -> dict:
    """Report an external M-Pesa reversal for independent finance verification."""
    return service.submit(
        "reversal",
        key,
        "",
        dict(
            account=account,
            original=original,
            code=code,
            event_date=event_date,
            amount=amount,
            reason=reason,
        ),
        True,
    )


@frappe.whitelist(methods=["GET"])
def status(operation: str, request_id: str) -> dict:
    """Return the current status and next action for a finance request submitted by the caller."""
    return service.status(operation, request_id, True)
