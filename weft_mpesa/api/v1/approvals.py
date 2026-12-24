"""Resolve permitted actions against pinned native workflow transitions."""

import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils import get_datetime, now_datetime

from weft_mpesa import posting, posting_access, posting_workflow
from weft_mpesa.checkout import notify
from weft_mpesa.configuration import authorized
from weft_mpesa.controls import ACCESS, CLAIM, individual
from weft_mpesa.environment import provisioned
from weft_mpesa.payment_replay import once


def _choices(row, access):
    if row.doctype == CLAIM:
        return posting_workflow.available(row)
    return posting_access.choices(row, access)


def _load(kind, name, lock=False):
    if kind not in (posting_workflow.POSTING, CLAIM):
        raise frappe.PermissionError
    row = authorized(kind, name, lock=lock)
    authorized("Company", row.company)
    if kind == posting_workflow.POSTING and row.sales_order:
        return row, posting_access.order_grant(row)
    account = (
        row.account if kind == CLAIM else authorized("Weft Verified Receipt", row.receipt).paybill
    )
    bill = authorized("Weft M-Pesa Account", account)
    if bill.company != row.company or not provisioned(bill):
        raise frappe.PermissionError
    sale = None
    filters = dict(
        actor=frappe.session.user, company=row.company, account=account, enabled=1, can_view=1
    )
    if kind == CLAIM:
        sale = authorized(row.sale_type, row.sale)
        authorized("POS Profile", row.profile)
        if sale.company != row.company or sale.pos_profile != row.profile:
            raise frappe.PermissionError
        filters["profile"] = row.profile
    else:
        if row.invoice:
            filters["allow_invoice"] = 1
            sale = authorized("Sales Invoice", row.invoice)
        filters["profile"] = ["is", "not set"]
    access = frappe.db.get_value(
        ACCESS, filters, ["identity_type", "can_approve", "branch"], as_dict=True
    )
    if not access or (sale and sale.company != row.company):
        raise frappe.PermissionError
    if any(
        branch and (not sale or branch != sale.get("branch"))
        for branch in (access.branch, bill.branch)
    ):
        raise frappe.PermissionError
    return row, access


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60)
def get(kind: str, name: str) -> dict:
    """Return current approval status, revision, stage and permitted workflow actions."""
    row, access = _load(kind, name)
    allowed = _choices(row, access)
    actions = [s["action"] for s in allowed if posting_access.submission(s)]
    return dict(
        status=row.status,
        revision=str(row.modified),
        stage=row.workflow_state,
        submissions=actions,
        actions=[s["action"] for s in allowed]
        if access.can_approve and access.identity_type == "Individual"
        else actions,
    )


def _apply(row, access, action, revision, submit):
    if str(row.modified) != revision:
        raise frappe.TimestampMismatchError
    choice = next((s for s in _choices(row, access) if s["action"] == action), None)
    if not choice or submit != posting_access.submission(choice):
        raise frappe.PermissionError
    if row.doctype == CLAIM:
        if get_datetime(row.expires) <= now_datetime():
            raise frappe.ValidationError
        if posting_workflow.transition(row, action):
            frappe.db.set_value(CLAIM, row.name, "status", "Approved")
        notify(row.actor)
    else:
        posting.decide(row.name, action, revision)
    return get(row.doctype, row.name)


def _act(kind, name, action, revision, key, submit):
    row, access = _load(kind, name, True)
    if not submit and (
        not individual() or access.identity_type != "Individual" or not access.can_approve
    ):
        raise frappe.PermissionError
    return once(
        key,
        ["approval", kind, name, action, revision, submit],
        lambda: _apply(row, access, action, revision, submit),
        company=row.company,
    )


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def submit(kind: str, name: str, action: str, revision: str, idempotency_key: str) -> dict:
    """Submit a checkout claim or posting for review using a submission workflow action.

    Requires the current document revision and a unique idempotency_key for safe retries.
    """
    return _act(kind, name, action, revision, idempotency_key, True)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def transition(kind: str, name: str, action: str, revision: str, idempotency_key: str) -> dict:
    """Apply an approval decision as an authorized Individual reviewer.

    Rejects Integration identities and stale revisions. Idempotent per idempotency_key.
    """
    return _act(kind, name, action, revision, idempotency_key, False)
