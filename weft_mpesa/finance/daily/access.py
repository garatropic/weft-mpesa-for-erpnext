"""Authorize a whole-account projection before reading its private indexes."""

from dataclasses import dataclass, field
from datetime import date

import frappe

from weft_mpesa.environment import provisioned

from ...configuration import BILL, authorized, settings_for
from ...controls import ACCESS
from ..common import manager, require


@dataclass(frozen=True)
class Scope:
    bill: object
    settings: object
    lock: bool
    external: bool
    requests: dict = field(default_factory=dict)
    summaries: dict = field(default_factory=dict)
    reviews: dict = field(default_factory=dict)


def scope(account, *, external=False, lock=False, submit=False):
    bill = authorized(BILL, account, lock=lock)
    authorized("Company", bill.company)
    if not provisioned(bill):
        raise frappe.PermissionError
    if external:
        filters = dict(
            actor=frappe.session.user,
            company=bill.company,
            account=bill.name,
            enabled=1,
            identity_type="Integration",
            read_daily=1,
            branch=bill.branch or ["is", "not set"],
            profile=["is", "not set"],
        )
        if submit:
            filters["submit_daily"] = 1
        if not frappe.db.get_value(ACCESS, filters, "name", for_update=lock):
            raise frappe.PermissionError
    else:
        manager()
    return Scope(bill, settings_for(bill.company, bill.environment, lock=lock), lock, external)


def day_key(day):
    try:
        return date.fromisoformat(day).isoformat()
    except (TypeError, ValueError):
        frappe.throw(frappe._("Select a valid Kenya date."))


def rows(ctx, kind, filters, fields):
    """Internal evidence only. Explicit account grant precedes this bounded read."""
    result = frappe.db.get_values(
        kind, filters, fields.split(), as_dict=True, order_by=None, limit=10001, for_update=ctx.lock
    )
    require(
        len(result) <= 10000,
        "Too many source rows for one reconciliation. Review the account history.",
    )
    return result


def staff_document(user=None):
    """Integration identities use the scoped API even if given a Desk role."""
    return not frappe.db.exists(
        ACCESS, dict(actor=user or frappe.session.user, identity_type="Integration")
    )


def staff_list(user=None):
    return "" if staff_document(user) else "1=0"
