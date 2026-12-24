"""Run in the native POS submission transaction, never create a second Payment Entry."""

from collections import defaultdict
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from .checkout import check_rule, fingerprint, update, validate_owner
from .checkout_search import eligible
from .controls import ACCESS, CLAIM
from .payment_replay import digest
from .payment_scope import claims, is_checkout, scope, total
from .receipts import RECEIPT


def _modes(doc):
    accounts = frappe.get_all(
        ACCESS,
        # Revoking the last cashier must not turn a managed mode into manual tender.
        filters=dict(company=doc.company, profile=doc.pos_profile),
        pluck="account",
        limit_page_length=0,
    )
    return (
        set(
            frappe.get_all(
                "Weft M-Pesa Account",
                filters=dict(name=["in", accounts]),
                pluck="mode_of_payment",
                limit_page_length=0,
            )
        )
        if accounts
        else set()
    )


def _validate(doc, row):
    ctx = scope(doc.doctype, doc.name, row.account, "can_claim", lock=True)
    validate_owner(ctx, row, row.generation)
    check_rule(ctx, row.operation)
    if (
        row.status not in ("Matched", "Approved")
        or get_datetime(row.expires) <= now_datetime()
        or row.fingerprint != fingerprint(doc)
        or row.mode != ctx.account.mode_of_payment
    ):
        frappe.throw(_("Review the checkout reservation before submitting."))
    if row.receipt:
        if not any(
            p.mode_of_payment == row.mode and p.account == ctx.account.collection_account
            for p in doc.payments
        ):
            frappe.throw(_("Check the M-Pesa collection account before submitting."))
        receipt = frappe.get_doc(RECEIPT, row.receipt, for_update=True)
        if not eligible(ctx, receipt, reserved=True) or Decimal(row.applied) + Decimal(
            row.excess
        ) != Decimal(receipt.amount_kes):
            frappe.throw(_("The payment is no longer available."))


def before_submit(doc, method=None):
    # Never accept a list of completed claims from an incoming document.
    doc.flags.weft_claims = []
    if (
        not is_checkout(doc)
        or doc.is_return
        or not doc.pos_profile
        or (doc.get("is_consolidated") and doc.get("pos_invoices"))
    ):
        return
    modes = _modes(doc)
    rows = claims(doc, True)
    if len(rows) > 50:
        frappe.throw(_("Review the checkout payments."))
    expected = defaultdict(Decimal)
    for row in rows:
        _validate(doc, row)
        if row.receipt:
            expected[row.mode] += Decimal(row.applied)
    active = frappe.db.get_values(
        "Weft STK Request",
        filters={
            "pos_invoice" if doc.doctype == "POS Invoice" else "invoice": doc.name,
            "status": ["not in", ["Paid", "Failed", "Cancelled", "Rejected"]],
        },
        fieldname=["name", "receipt_key", "status"],
        as_dict=True,
        limit=51,
        for_update=True,
    )
    if len(active) > 50:
        frappe.throw(_("Review the outstanding payment requests."))
    for req in active:
        if not any(
            (r.receipt and r.receipt == req.receipt_key)
            or (
                req.status in ("Needs reconciliation", "Unconfirmed")
                and r.name == digest("fallback", req.name)
            )
            for r in rows
        ):
            frappe.throw(
                _("Resolve the outstanding M-Pesa prompt or approve an alternative payment.")
            )
    paid = defaultdict(Decimal)
    for p in doc.payments:
        if p.mode_of_payment in modes | set(expected) and (
            p.mode_of_payment in paid or (p.amount or 0) < 0
        ):
            frappe.throw(_("Use one non-negative payment row per M-Pesa mode."))
        paid[p.mode_of_payment] += Decimal(str(p.amount or 0))
    if any(paid[m] != expected[m] for m in modes | set(expected)) or sum(expected.values()) > total(
        doc
    ):
        frappe.throw(_("M-Pesa amounts must match the verified reservations."))
    doc.flags.weft_claims = [r.name for r in rows]


def on_submit(doc, method=None):
    for key in doc.flags.get("weft_claims") or []:
        row = frappe.get_doc(CLAIM, key, for_update=True)
        payment = next(
            (p.name for p in doc.payments if p.mode_of_payment == row.mode and p.amount), None
        )
        if row.receipt:
            if not payment:
                frappe.throw(_("Missing native POS payment."))
            frappe.db.set_value(
                "Weft Posting",
                row.receipt,
                dict(
                    status="POS excess review" if Decimal(row.excess) else "POS settled",
                    allocated=row.applied,
                    detail=doc.name,
                    retry_at=None,
                ),
            )
            request = frappe.db.get_value("Weft STK Request", dict(receipt_key=row.receipt))
            if request:
                frappe.db.set_value("Weft STK Request", request, "status", "Paid")
        update(row, status="Completed", payment_row=payment if row.receipt else None)
