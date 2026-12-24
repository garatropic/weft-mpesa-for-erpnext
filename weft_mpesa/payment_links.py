"""A revocable capability for one invoice. The URL fragment never reaches access logs."""

import hmac
import re
import secrets
from datetime import timedelta
from decimal import Decimal

import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils import get_datetime, get_url, now_datetime

from . import stk_service
from .configuration import BILL, COMPANY, authorized, effective, settings_for
from .daraja.callback_urls import public_origin
from .environment import provisioned
from .finance.common import manager, require
from .payment_replay import digest
from .payment_scope import remaining
from .policies.advances import permits_prompt
from .receipt_records import append_record

LINK = "Weft Payment Link"
PR = "Payment Request"


def _check(req, invoice, bill):
    if not (
        provisioned(bill)
        and req.docstatus == invoice.docstatus == 1
        and req.payment_request_type == "Inward"
        and req.reference_doctype == "Sales Invoice"
        and invoice.name == req.reference_name
        and req.status in ("Requested", "Partially Paid", "Paid")
        and req.party_type == "Customer"
        and req.party == invoice.customer
        and req.currency == invoice.currency == "KES"
        and req.party_account_currency in ("KES", None, "")
        and not invoice.is_return
        and not invoice.is_pos
        and req.company == invoice.company == bill.company
        and (not bill.branch or bill.branch == invoice.get("branch"))
        and (not req.payment_account or req.payment_account == bill.collection_account)
    ):
        raise frappe.PermissionError


def _url(link):
    origin = public_origin(get_url(allow_header_override=False))
    require(origin, "Set the trusted public HTTPS site URL first.")
    return (
        origin
        + "/weft_pay#"
        + link.name
        + "."
        + digest("payment-link", frappe.local.site, link.name)
    )


@frappe.whitelist(methods=["POST"])
def manage(request: str, action: str, account: str = "", days: int = 0) -> str:
    manager()
    req = authorized(PR, request, lock=True)
    req.check_permission("write")
    authorized("Company", req.company)
    active = frappe.db.get_value(
        LINK, dict(payment_request=request, revoked=0), "name", for_update=True
    )
    if active:
        old = authorized(LINK, active, lock=True)
        old_bill = authorized(BILL, old.account)
        if action == "copy":
            old_bill.check_permission("write")
            _check(req, authorized("Sales Invoice", old.invoice), old_bill)
            require(
                req.docstatus == 1 and get_datetime(old.expires) > now_datetime(),
                "Replace the expired link.",
            )
            return _url(old)
        require(action in ("replace", "revoke"), "Choose an action.")
        frappe.db.set_value(LINK, active, "revoked", 1)
    if action == "revoke":
        return ""
    require(action == "replace", "Create a payment link first.")
    invoice = authorized("Sales Invoice", req.reference_name, lock=True)
    bill = authorized(BILL, account, lock=True)
    bill.check_permission("write")
    _check(req, invoice, bill)
    settings = settings_for(req.company, bill.environment, lock=True)
    days = days or settings.link_days or 30
    require(
        0 < days <= 3650
        and req.outstanding_amount > 0
        and invoice.outstanding_amount > 0
        and stk_service.available(invoice, bill, settings),
        "Check the link lifetime, account and request balance.",
    )
    name = secrets.token_hex(24)
    append_record(
        LINK,
        name,
        company=req.company,
        account=account,
        invoice=invoice.name,
        payment_request=request,
        expires=now_datetime() + timedelta(days=days),
    )
    result = _url(frappe.get_doc(LINK, name))
    for channel in ("email", "sms", "whatsapp"):
        if settings.get("invite_" + channel):
            require(
                req.mute_email or not req.payment_gateway,
                "Disable native email before sending Weft invitations.",
            )
            frappe.enqueue(
                "weft_mpesa.invitations.send", name=name, channel=channel, enqueue_after_commit=True
            )
    return result


def _invoice(name, lock):
    # Public refreshes only need the header, never the invoice lines or taxes.
    if lock:
        return frappe.get_doc("Sales Invoice", name, for_update=True)
    fields = [
        "name",
        "docstatus",
        "company",
        "customer",
        "currency",
        "is_return",
        "is_pos",
        "outstanding_amount",
    ]
    if frappe.get_meta("Sales Invoice").has_field("branch"):
        fields.append("branch")
    invoice = frappe.db.get_value("Sales Invoice", name, fields, as_dict=True)
    if not invoice:
        raise frappe.PermissionError
    invoice.doctype = "Sales Invoice"
    return invoice


def resolve(name, lock=False):
    # Take the parent lock before the link, matching replacement and revocation.
    request = frappe.db.get_value(LINK, name, "payment_request")
    if not request:
        raise frappe.PermissionError
    req = frappe.get_doc(PR, request, for_update=lock)
    link = frappe.get_doc(LINK, name, for_update=lock)
    if link.payment_request != req.name:
        raise frappe.PermissionError
    if link.revoked or get_datetime(link.expires) <= now_datetime():
        raise frappe.PermissionError
    invoice = _invoice(link.invoice, lock)
    bill = frappe.get_doc(BILL, link.account, for_update=lock)
    _check(req, invoice, bill)
    if link.company != bill.company:
        raise frappe.PermissionError
    key = frappe.db.get_value(
        COMPANY, dict(company=bill.company, environment=bill.environment), "name"
    )
    if not key:
        raise frappe.PermissionError
    settings = frappe.get_doc(COMPANY, key, for_update=lock)
    return link, invoice, req, bill, settings


def _context(token, lock=False):
    if not re.fullmatch(r"[a-f0-9]{48}\.[a-f0-9]{64}", token):
        raise frappe.PermissionError
    name, signature = token.split(".")
    if not hmac.compare_digest(signature, digest("payment-link", frappe.local.site, name)):
        raise frappe.PermissionError
    return resolve(name, lock)


def _balance(invoice, req, settings, lock=False):
    if invoice.outstanding_amount <= 0 or (req.status == "Paid" and not settings.continue_payment):
        return Decimal(0)
    return remaining(invoice, lock=lock, request=None if req.status == "Paid" else req)


# A signed site-specific capability is verified before any document lookup.
# nosemgrep: guest-whitelisted-method
@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=90, seconds=60)
def status(token: str) -> dict:
    link, invoice, req, bill, settings = _context(token)
    rows = frappe.db.get_values(
        stk_service.REQUEST,
        {"payment_link": link.name},
        ["status", "amount_kes"],
        order_by="creation desc",
        limit=1,
        as_dict=True,
    )
    policy = effective(settings, bill)
    balance = _balance(invoice, req, settings)
    partial = policy["partial_payments"] == "Accept"
    cap = int(policy["max_kes"])
    maximum = min(int(balance), cap)
    return dict(
        balance=str(invoice.outstanding_amount),
        request_balance=str(req.outstanding_amount),
        available=str(balance),
        maximum=maximum if permits_prompt(maximum, balance, cap, partial) else 0,
        partial=partial,
        enabled=stk_service.available(invoice, bill, settings) and not stk_service.isolated(),
        environment=bill.environment,
        latest=rows[0] if rows else None,
    )


# A signed site-specific capability is verified before any document lookup.
# nosemgrep: guest-whitelisted-method
@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=6, seconds=60)
def prompt(token: str, phone: str, amount: int, attempt: str) -> bool:
    return _prompt(token, phone, amount, attempt)


def _prompt(token: str, phone: str, amount: int, attempt: str) -> bool:
    link, invoice, req, bill, settings = _context(token, True)
    require(bool(re.fullmatch("[a-f0-9-]{36}", attempt)), "Reload the payment page.")
    key = digest("link", link.name, attempt)
    signature = digest(link.name, attempt, phone, amount)
    existing = frappe.db.get_value(
        stk_service.REQUEST,
        {"request_token": key},
        ["payment_link", "intent_hash"],
        as_dict=True,
        for_update=True,
    )
    if existing:
        if existing.payment_link != link.name or existing.intent_hash != signature:
            raise frappe.TimestampMismatchError
        return True
    require(0 < amount <= _balance(invoice, req, settings, True), "Check the amount still due.")
    stk_service.initiate(
        invoice,
        bill,
        settings,
        phone,
        amount,
        key,
        signature,
        request=None if req.status == "Paid" else req,
        link=link.name,
    )
    return True
