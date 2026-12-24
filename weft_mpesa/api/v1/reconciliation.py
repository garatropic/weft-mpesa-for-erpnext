"""Scoped reads and proposals. Integrations cannot exercise staff decisions."""

import frappe

from ...finance.common import require
from ...finance.daily import service, views


@frappe.whitelist(methods=["GET"])
def daily(account: str, day: str) -> dict:
    """Return daily reconciliation totals, sign-off state, balance breakdown and revision."""
    result = views.view(account, day, external=True)
    result.pop("items")
    result.pop("candidates")
    return result


def page(account, day, revision, cursor, limit, kind):
    """Return a cursor-paginated slice of daily reconciliation rows for a pinned revision."""
    result = views.view(account, day, external=True)
    require(
        result["revision"] == revision and 0 <= cursor <= 20000 and 1 <= limit <= 100,
        "Refresh the day and check pagination.",
    )
    rows = result[kind]
    if kind == "items":
        rows = [r for r in rows if r["action"]]
    return dict(
        items=rows[cursor : cursor + limit],
        next_cursor=cursor + limit if cursor + limit < len(rows) else None,
    )


@frappe.whitelist(methods=["GET"])
def discrepancies(account: str, day: str, revision: str, cursor: int = 0, limit: int = 50) -> dict:
    """List daily reconciliation items that require review for the given day and revision."""
    return page(account, day, revision, cursor, limit, "items")


@frappe.whitelist(methods=["GET"])
def candidates(account: str, day: str, revision: str, cursor: int = 0, limit: int = 50) -> dict:
    """List eligible settlement and fee activity rows through the selected day."""
    return page(account, day, revision, cursor, limit, "candidates")


@frappe.whitelist(methods=["POST"])
def propose_settlement(
    account: str,
    day: str,
    key: str,
    revision: str,
    transfer: str,
    ledger: str,
    receipts: list[str],
    deductions: list[str],
) -> dict:
    """Submit a bank settlement proposal for staff approval using a pinned daily revision."""
    return service.submit(
        account,
        "settlement",
        day,
        key,
        revision,
        dict(transfer=transfer, ledger=ledger, receipts=receipts, deductions=deductions),
        external=True,
    )


@frappe.whitelist(methods=["POST"])
def propose_fees(account: str, day: str, key: str, revision: str, codes: list[str]) -> dict:
    """Submit an M-Pesa fee expense proposal for unclaimed fee codes on the selected day."""
    return service.submit(account, "fees", day, key, revision, dict(codes=codes), external=True)


@frappe.whitelist(methods=["GET"])
def status(account: str, operation: str, request_id: str) -> dict:
    """Return status for a daily reconciliation proposal created by the calling integration."""
    return views.status(account, operation, request_id)
