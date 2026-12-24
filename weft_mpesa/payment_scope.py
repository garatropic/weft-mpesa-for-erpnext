"""Resolve narrow server capabilities without exposing collection credentials to cashiers."""

from dataclasses import dataclass
from decimal import Decimal

import frappe
from frappe import _
from frappe.model.document import Document

from weft_mpesa.environment import provisioned

from .configuration import BILL, COMPANY, authorized
from .controls import ACCESS, CLAIM
from .policies.eligible import Reservation, eligible


@dataclass(frozen=True)
class Scope:
    sale: Document
    account: Document
    settings: Document
    grant: frappe._dict


def sale_document(kind: str, name: str, lock=False):
    if (
        kind not in ("Sales Invoice", "POS Invoice", "Sales Order")
        or not name
        or frappe.session.user == "Guest"
    ):
        raise frappe.PermissionError
    sale = authorized(kind, name, lock=lock)
    authorized("Company", sale.company)
    if (
        sale.currency != "KES"
        or sale.get("is_return")
        or (sale.docstatus == 2 and kind != "Sales Order")
    ):
        raise frappe.PermissionError
    if kind == "Sales Order":
        authorized("Customer", sale.customer)
    if is_checkout(sale):
        if not sale.pos_profile or sale.owner != frappe.session.user:
            raise frappe.PermissionError
        profile = authorized("POS Profile", sale.pos_profile)
        if profile.company != sale.company or profile.disabled:
            raise frappe.PermissionError
    return sale


def is_checkout(sale):
    return sale.doctype == "POS Invoice" or bool(sale.get("is_pos"))


def permissions(sale, account, action):
    filters = dict(actor=frappe.session.user, enabled=1, company=sale.company, account=account)
    if is_checkout(sale):
        filters["profile"] = sale.pos_profile
    else:
        filters["profile"] = ["is", "not set"]
        filters["allow_order" if sale.doctype == "Sales Order" else "allow_invoice"] = 1
    grant = frappe.db.get_value(
        ACCESS,
        filters,
        [
            "name",
            "branch",
            "identity_type",
            "can_view",
            "can_prompt",
            "can_claim",
            "can_approve",
            "lookback_minutes",
            "allow_split",
        ],
        as_dict=True,
    )
    if (
        not grant
        or not grant.get(action)
        or (sale.doctype == "Sales Order" and not grant.can_view)
        or (grant.branch and grant.branch != sale.get("branch"))
    ):
        raise frappe.PermissionError
    return grant


def scope(kind, sale, account, action="can_view", *, lock=False, replay=False):
    doc = sale_document(kind, sale, lock)
    grant = permissions(doc, account, action)
    bill = frappe.get_doc(BILL, account, for_update=lock)
    if (
        bill.company != doc.company
        or not provisioned(bill)
        or (bill.branch and bill.branch != doc.get("branch"))
    ):
        raise frappe.PermissionError
    if is_checkout(doc):
        if not any(
            p.mode_of_payment == bill.mode_of_payment
            for p in authorized("POS Profile", doc.pos_profile).payments
        ):
            raise frappe.PermissionError
        if action != "can_view" and not (replay and doc.docstatus == 1):
            doc.check_permission("write")
            if doc.docstatus != 0:
                frappe.throw(_("Use a saved checkout draft."))
    elif action == "can_claim":
        raise frappe.PermissionError
    key = frappe.db.get_value(
        COMPANY, dict(company=doc.company, environment=bill.environment), for_update=lock
    )
    if not key:
        raise frappe.PermissionError
    settings = frappe.get_doc(COMPANY, key)
    return Scope(doc, bill, settings, grant)


def total(sale):
    return Decimal(str(sale.rounded_total or sale.grand_total))


def claims(sale, lock=False):
    return frappe.db.get_values(
        CLAIM,
        dict(
            sale_type=sale.doctype,
            sale=sale.name,
            status=["in", ["Reserved", "Awaiting approval", "Matched", "Approved"]],
        ),
        "*",
        as_dict=True,
        for_update=lock,
        order_by="name asc",
        limit=51,
    )


def invoice_holds(sale, lock):
    rows = frappe.db.get_values(
        "Weft STK Request",
        dict(company=sale.company, invoice=sale.name, status="Verified"),
        ["receipt_key", "amount_kes", "payment_request"],
        limit=51,
        as_dict=True,
        for_update=lock,
        order_by="name asc",
    )
    if len(rows) > 50 or any(not r.receipt_key for r in rows):
        frappe.throw(_("Review verified payments before collecting."))
    return tuple(
        Reservation(r.receipt_key, Decimal(r.amount_kes), r.payment_request or "") for r in rows
    )


def remaining(sale, *, lock=True, request=None):
    if sale.doctype == "Sales Order":
        from .order_balance import remaining as order_remaining

        return order_remaining(sale, lock)
    if not is_checkout(sale):
        return eligible(
            Decimal(str(sale.outstanding_amount)),
            invoice_holds(sale, lock),
            request=request.name if request else "",
            requested=Decimal(str(request.outstanding_amount)) if request else None,
        )
    rows = claims(sale, lock)
    if len(rows) >= 50:
        frappe.throw(_("Review the existing checkout payments."))
    return eligible(
        total(sale), tuple(Reservation(r.receipt, Decimal(r.applied)) for r in rows if r.receipt)
    )
