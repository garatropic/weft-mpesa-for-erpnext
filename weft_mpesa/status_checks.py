"""Scoped, asynchronous receipt inquiries. Status observations never write the ledger."""

import hashlib
import re
import secrets
from datetime import timedelta
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime
from frappe.utils.password import get_encryption_key

from weft_mpesa.environment import provisioned

from . import transactions
from .configuration import BILL, authorized
from .daraja.callback_urls import route_path
from .daraja.callbacks import _amount
from .daraja.transaction_status import Response, evaluate, query
from .paybill_setup import callback_origin, isolated
from .receipt_records import append_record
from .routing import credentials_for

CHECK = "Weft Transaction Check"


def unavailable(bill):
    if not provisioned(bill) or isolated():
        return _("Transaction checks require a connected, provisioned account.")
    if not callback_origin(bill):
        return _("Configure a public HTTPS site or gateway in Advanced callback settings.")
    if not bill.consumer_key or not bill.consumer_secret:
        return _("Save the Daraja consumer key and secret first.")
    if not bill.initiator or not bill.security_credential:
        return _(
            "Enter the operator and encrypted credential under Advanced · Transaction verification."
        )
    return ""


@frappe.whitelist(methods=["POST"])
def verify_transaction(name: str, transaction: str, amount: str = "", reference: str = "") -> str:
    bill = authorized(BILL, name, lock=True)
    bill.check_permission("write")
    authorized("Company", bill.company)
    reason = unavailable(bill)
    if reason:
        frappe.throw(reason)
    if not re.fullmatch("[A-Z0-9]{1,20}", transaction):
        frappe.throw(_("Enter the M-Pesa receipt number using uppercase letters and digits."))
    if len(reference) > 120 or not reference.isprintable() or "<" in reference or ">" in reference:
        frappe.throw(_("Enter a plain account reference of up to 120 characters."))
    try:
        expected = format(_amount(amount), ".2f") if amount else ""
    except ValueError:
        frappe.throw(_("Enter a positive KES amount with up to two decimal places."))
    credentials = credentials_for(name, include_passkey=False)
    previous = frappe.db.get_value(
        CHECK,
        {"paybill": name, "transaction_id": transaction},
        ["name", "status", "creation", "amount_kes", "payment_reference"],
        order_by="creation desc",
        as_dict=True,
        for_update=True,
    )
    if previous and previous.status == "Pending":
        if get_datetime(previous.creation) > now_datetime() - timedelta(minutes=5):
            if (previous.amount_kes or "", previous.payment_reference or "") != (
                expected,
                reference,
            ):
                frappe.throw(_("A check with different details is pending for this receipt."))
            return previous.name
        frappe.db.set_value(CHECK, previous.name, "status", "Timed out")
    key = secrets.token_hex(16)
    append_record(
        CHECK,
        key,
        company=bill.company,
        paybill=name,
        shortcode=bill.shortcode,
        transaction_id=transaction,
        status="Pending",
        amount_kes=expected,
        payment_reference=reference,
    )
    origin = callback_origin(bill)
    urls = [
        origin + route_path(key, channel, frappe.local.site, get_encryption_key())
        for channel in ("status_result", "status_timeout")
    ]
    ack = query(
        credentials, bill.initiator, bill.get_password("security_credential"), transaction, *urls
    )
    frappe.db.set_value(
        CHECK,
        key,
        dict(status=ack.status, conversation=ack.conversation, originator=ack.originator),
    )
    return key


def record_result(name: str, result: Response, *, timeout: bool) -> bool:
    # Match the lock order of submission and the other register writers.
    paybill = frappe.db.get_value(CHECK, name, "paybill")
    if not paybill or not frappe.db.get_value(BILL, paybill, "name", for_update=True):
        return False
    row = frappe.db.get_value(
        CHECK,
        name,
        [
            "company",
            "paybill",
            "conversation",
            "originator",
            "status",
            "transaction_id",
            "shortcode",
            "amount_kes",
            "payment_reference",
            "result_digest",
        ],
        as_dict=True,
        for_update=True,
    )
    if not row or (row.conversation, row.originator) != (result.conversation, result.originator):
        return False
    facts = dict(
        result_code=result.code,
        reported_amount=format(result.amount, ".2f") if result.amount is not None else "",
        reported_shortcode=result.shortcode,
        reported_receipt=result.transaction,
        reported_reference=result.reference if result.reference is not None else "(missing)",
        reported_currency=result.currency,
        completed="Yes" if result.completed else "Unconfirmed",
    )
    digest = hashlib.sha256(str((timeout, facts)).encode()).hexdigest()
    if row.result_digest:
        if digest != row.result_digest and not timeout:
            frappe.db.set_value(CHECK, name, "status", "Conflict")
            transactions.flag_conflict(
                frappe.db.get_value(BILL, row.paybill, "environment"),
                row.shortcode,
                row.transaction_id,
            )
        return True
    if row.status != "Pending":
        return False
    status = (
        "Timed out"
        if timeout
        else evaluate(
            result,
            row.transaction_id,
            row.shortcode,
            Decimal(row.amount_kes) if row.amount_kes else None,
            row.payment_reference or "",
        )
    )
    frappe.db.set_value(
        CHECK, name, dict(**facts, status=status, answered=now_datetime(), result_digest=digest)
    )
    if not timeout:
        row.update(facts)
        row.update(dict(name=name, status=status))
        transactions.record(transactions.from_check(row))
    return True
