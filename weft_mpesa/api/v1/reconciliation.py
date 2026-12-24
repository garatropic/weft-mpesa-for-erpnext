"""Scoped reads and proposals. Integrations cannot exercise staff decisions."""

import frappe

from ...finance.common import require
from ...finance.daily import service, views


@frappe.whitelist(methods=["GET"])
def daily(account: str, day: str) -> dict:
    result = views.view(account, day, external=True)
    result.pop("items")
    result.pop("candidates")
    return result


def page(account, day, revision, cursor, limit, kind):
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
    return page(account, day, revision, cursor, limit, "items")


@frappe.whitelist(methods=["GET"])
def candidates(account: str, day: str, revision: str, cursor: int = 0, limit: int = 50) -> dict:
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
    return service.submit(account, "fees", day, key, revision, dict(codes=codes), external=True)


@frappe.whitelist(methods=["GET"])
def status(account: str, operation: str, request_id: str) -> dict:
    return views.status(account, operation, request_id)
