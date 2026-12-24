"""Daraja sandbox ingress. Replies are wire-level acknowledgments only."""

import hmac
import json
import re
from time import monotonic

import frappe
from werkzeug.wrappers import Response

from .callback_store import receiver, retain, sandbox_bill, validation_decision
from .daraja.callback_urls import route_path
from .daraja.callbacks import MAX_BODY, parse


def _reply(code: str, description: str, status: int = 200) -> Response:
    return Response(
        json.dumps({"ResultCode": code, "ResultDesc": description}),
        status=status,
        mimetype="application/json",
    )


def protect_dispatch():
    """Clear form_dict on callback paths so request bodies cannot override Frappe's cmd dispatch."""
    # Frappe checks form_dict.cmd before dispatching API paths. Never allow a
    # callback body to select a different method. parse() rejects the raw field.
    if frappe.request.path.startswith("/api/method/weft_mpesa.callbacks."):
        frappe.form_dict.clear()


def _receiver_name(channel: str) -> str | None:
    request = frappe.request
    match = re.fullmatch(
        rf"/api/method/weft_mpesa\.callbacks\.{channel}/([a-zA-Z0-9_-]{{1,64}})/[a-f0-9]{{64}}",
        request.path,
    )
    key = frappe.conf.get("encryption_key")
    if (
        not match
        or not key
        or (frappe.conf.get("pause_scheduler") and frappe.conf.get("mute_emails"))
    ):
        return None
    name = match[1]
    expected = route_path(name, channel, frappe.local.site, key)
    return name if hmac.compare_digest(request.path, expected) else None


def _allowed() -> bool:
    # The reverse proxy strips inbound headers and adds this site-local secret.
    # It authorizes this route only. It cannot establish payment or sender identity.
    secret = frappe.conf.get("weft_sandbox_ingress")
    supplied = frappe.request.headers.get("X-Weft-Ingress", "")
    return (
        isinstance(secret, str)
        and re.fullmatch(r"[0-9a-fA-F]{64}", secret) is not None
        and supplied.isascii()
        and hmac.compare_digest(secret, supplied)
    )


def _receive(*, validation: bool = False, stk: bool = False) -> Response:
    started = monotonic()
    request = frappe.request
    channel = "validation" if validation else "stk" if stk else "confirmation"
    name = _receiver_name(channel)
    if not name and (
        request.path != f"/api/method/weft_mpesa.callbacks.{channel}" or not _allowed()
    ):
        return _reply("1", "Unavailable", 403)
    rejected = _reply("C2B00016", "Rejected") if validation else _reply("1", "Rejected", 400)
    if (
        request.mimetype != "application/json"
        or request.query_string
        or not 0 < (request.content_length or 0) <= MAX_BODY
    ):
        return rejected
    notice = parse(request.get_data(), stk=stk)
    if notice is None:
        return rejected
    try:
        bill = (
            receiver(name, lock=not validation) if name else sandbox_bill(stk, lock=not validation)
        )
        if (
            not bill
            or (not stk and notice.shortcode != bill.shortcode)
            or (notice.account_type and notice.account_type != bill.account_type)
        ):
            return _reply("C2B00015", "Rejected") if validation else rejected
        if validation:
            enabled = (
                bill.external_validation if name else frappe.conf.get("weft_sandbox_validation")
            )
            if enabled != 1:
                return rejected
            decision = validation_decision(bill, notice)
            # Leave one second of the approximate eight-second window for delivery.
            if monotonic() - started >= 7:
                return rejected
            if decision.action == "Reject":
                if decision.rejection == "amount":
                    return _reply("C2B00013", "Rejected")
                if decision.rejection == "reference":
                    return _reply("C2B00012", "Rejected")
                return rejected
        else:
            retain(bill, notice)
    except Exception:
        # Never propagate provider input into a framework traceback or acknowledge
        # a failed write. Reject validation explicitly even on a storage outage.
        frappe.db.rollback()
        return rejected if validation else _reply("1", "Unavailable", 503)
    return _reply("0", "Accepted")


# Daraja has no Desk session. See docs/engineering/sandbox.md for the ingress contract.
# nosemgrep: guest-whitelisted-method
@frappe.whitelist(allow_guest=True, methods=["POST"])
def validation() -> Response:
    """Receive and evaluate a sandbox Daraja C2B external validation callback."""
    return _receive(validation=True)


# Daraja has no Desk session. See docs/engineering/sandbox.md for the ingress contract.
# nosemgrep: guest-whitelisted-method
@frappe.whitelist(allow_guest=True, methods=["POST"])
def confirmation() -> Response:
    """Receive and retain an unverified sandbox Daraja C2B confirmation callback."""
    return _receive()


# Daraja has no Desk session. See docs/engineering/sandbox.md for the ingress contract.
# nosemgrep: guest-whitelisted-method
@frappe.whitelist(allow_guest=True, methods=["POST"])
def stk() -> Response:
    """Receive and retain an unverified sandbox Daraja STK Push callback."""
    return _receive(stk=True)


def _status_callback(*, timeout: bool) -> Response:
    from .daraja.transaction_status import parse_result
    from .status_checks import record_result

    name = _receiver_name("status_timeout" if timeout else "status_result")
    if not name:
        return _reply("1", "Unavailable", 403)
    request = frappe.request
    if (
        request.mimetype != "application/json"
        or request.query_string
        or not 0 < (request.content_length or 0) <= MAX_BODY
    ):
        return _reply("1", "Rejected", 400)
    try:
        result = parse_result(request.get_data())
    except (ValueError, TypeError, ArithmeticError, RecursionError):
        return _reply("1", "Rejected", 400)
    try:
        if not record_result(name, result, timeout=timeout):
            return _reply("1", "Rejected", 400)
    except Exception:
        frappe.db.rollback()
        return _reply("1", "Unavailable", 503)
    return _reply("0", "Accepted")


# Daraja has no Desk session. See docs/engineering/sandbox.md for the ingress contract.
# nosemgrep: guest-whitelisted-method
@frappe.whitelist(allow_guest=True, methods=["POST"])
def status_result() -> Response:
    """Receive a sandbox Daraja Transaction Status query result callback."""
    return _status_callback(timeout=False)


# Daraja has no Desk session. See docs/engineering/sandbox.md for the ingress contract.
# nosemgrep: guest-whitelisted-method
@frappe.whitelist(allow_guest=True, methods=["POST"])
def status_timeout() -> Response:
    """Receive a sandbox Daraja Transaction Status queue timeout callback."""
    return _status_callback(timeout=True)
