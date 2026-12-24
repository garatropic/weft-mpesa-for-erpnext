"""Shared STK reservation, submission and callback correlation for all sale types."""

import hmac
from datetime import timedelta
from decimal import Decimal

import frappe
from daraja import DarajaError
from daraja.formats import normalize_phone
from frappe import _
from frappe.utils import now_datetime
from frappe.utils.password import get_encryption_key

from weft_mpesa.environment import provisioned

from . import activation
from .configuration import BILL, authorized, effective
from .daraja.callbacks import Notice
from .daraja.express import request_prompt
from .order_balance import ORDER, snapshot
from .paybill_setup import destinations, isolated
from .policies.advances import permits_prompt
from .receipt_records import append_record
from .routing import credentials_for

REQUEST = "Weft STK Request"


def available(doc, bill, settings):
    if (
        bill.company != doc.company
        or not provisioned(bill)
        or (bill.branch and bill.branch != doc.get("branch"))
    ):
        return False
    return bool(
        not settings.paused
        and not settings.pending_review
        and not bill.pending_review
        and (bill.stk or settings.stk) == "Enabled"
        and bill.passkey
        and bill.consumer_key
        and bill.consumer_secret
        and (bill.account_type != "Till" or bill.stk_shortcode)
        and destinations(bill).get("stk")
        and activation.active(bill, settings)
    )


def _payer(doc, phone, policy, link=None):
    customer = (
        frappe.get_doc("Customer", doc.customer) if link else authorized("Customer", doc.customer)
    )
    if customer.disabled:
        frappe.throw(_("This customer is disabled."))
    try:
        number = normalize_phone(phone)
        if policy["payer_phone"] == "Registered only" and number != normalize_phone(
            customer.mobile_no or ""
        ):
            frappe.throw(_("Use the customer's registered mobile number."))
    except DarajaError:
        frappe.throw(_("Check the Kenyan mobile number and customer record."))
    return number


def _limits(doc, policy, number, link=None):
    digest = hmac.digest(get_encryption_key().encode(), number.encode(), "sha256").hex()
    for field, value, setting in (
        ("payment_link", link, "per_user_hour")
        if link
        else ("owner", frappe.session.user, "per_user_hour"),
        ("phone_key", digest, "per_phone_hour"),
    ):
        filters = {
            "company": doc.company,
            field: value,
            "creation": [">=", now_datetime() - timedelta(hours=1)],
        }
        if frappe.db.count(REQUEST, filters) >= int(policy[setting]):
            frappe.throw(_("The hourly prompt limit has been reached."))
    active = frappe.db.get_values(
        REQUEST,
        {
            "sales_order"
            if doc.doctype == ORDER
            else "pos_invoice"
            if doc.doctype == "POS Invoice"
            else "invoice": doc.name,
            "status": ["not in", ["Rejected", "Failed", "Paid", "Cancelled"]],
        },
        ["status", "receipt_key"],
        as_dict=True,
        for_update=True,
        limit=51,
    )
    from .payment_scope import is_checkout

    if not is_checkout(doc):
        if len(active) > 50:
            frappe.throw(_("Review pending payments."))
        active = [r for r in active if r.status != "Verified" or not r.receipt_key]
    if active:
        from .payment_scope import claims

        matched = (
            {r.receipt for r in claims(doc, True) if r.status in ("Matched", "Approved")}
            if is_checkout(doc)
            else set()
        )
        if len(active) > 50 or any(
            r.status != "Verified" or not r.receipt_key or r.receipt_key not in matched
            for r in active
        ):
            frappe.throw(_("Check the existing STK request before sending another prompt."))
    return digest


def initiate(
    doc, bill, settings, phone, amount, token=None, signature=None, *, request=None, link=None
):
    from . import stk_target
    from .routing import _account_credentials

    account = bill.name
    if isolated():
        raise frappe.PermissionError
    policy = effective(settings, bill)
    if not available(doc, bill, settings):
        frappe.throw(
            _("Check the saved STK credentials, callback URL, approvals and collection settings.")
        )
    callback = destinations(bill)["stk"]
    balance = stk_target.balance(doc, request=request)
    if not permits_prompt(
        amount, balance, int(policy["max_kes"]), policy["partial_payments"] == "Accept"
    ):
        frappe.throw(_("Check the outstanding balance and payment limits."))
    number = _payer(doc, phone, policy, link)
    digest = _limits(doc, policy, number, link)
    reference = stk_target.reference(doc, external=bool(token))
    credentials = _account_credentials(bill) if token else credentials_for(account)
    key = frappe.generate_hash(length=20)
    append_record(
        REQUEST,
        key,
        company=doc.company,
        invoice=doc.name if doc.doctype == "Sales Invoice" else None,
        pos_invoice=doc.name if doc.doctype == "POS Invoice" else None,
        sales_order=doc.name if doc.doctype == ORDER else None,
        order_customer=doc.customer if doc.doctype == ORDER else None,
        order_snapshot=snapshot(doc) if doc.doctype == ORDER else None,
        payment_link=link,
        payment_request=request.name if request else None,
        request_token=token,
        intent_hash=signature,
        account=account,
        amount_kes=format(amount, ".2f"),
        reference=reference,
        phone_key=digest,
        business_code=credentials.business_code,
        status="Unconfirmed",
    )
    if (
        token
        and frappe.db.get_value(REQUEST, dict(request_token=token), "name", for_update=True) != key
    ):
        raise frappe.TimestampMismatchError
    # Persist the reservation before network I/O. A crash must not permit a second prompt.
    frappe.db.commit()  # nosemgrep: frappe-manual-commit
    result = request_prompt(credentials, number, amount, reference, callback)
    # A fast callback can be retained before Daraja returns its request IDs.
    frappe.db.get_value(BILL, account, "name", for_update=True)
    frappe.db.set_value(
        REQUEST,
        key,
        dict(
            status=result.status,
            next_check=now_datetime() + timedelta(minutes=1)
            if result.status == "Pending" and policy["retry_policy"] == "Bounded status queries"
            else None,
            merchant=result.merchant,
            checkout=result.checkout,
            diagnostic=result.diagnostic,
        ),
    )
    if result.status == "Pending":
        notices = frappe.db.get_values(
            "Weft Sandbox Notice",
            filters=dict(
                company=bill.company,
                paybill=account,
                channel="STK",
                checkout_id=result.checkout,
                merchant_id=result.merchant,
            ),
            fieldname=["transaction_id", "amount_kes", "result_code"],
            as_dict=True,
            for_update=True,
            limit=2,
        )
        for row in notices:
            correlate(
                bill,
                Notice(
                    row.transaction_id,
                    Decimal(row.amount_kes) if row.amount_kes else None,
                    checkout=result.checkout,
                    merchant=result.merchant,
                    code=row.result_code,
                ),
            )
    if link:
        from .live import changed

        changed(frappe.get_doc(REQUEST, key))
        return key
    frappe.publish_realtime(
        "weft.stk.status_changed", dict(request_id=key), user=frappe.session.user, after_commit=True
    )
    return key


def correlate(bill, notice):
    if not notice.checkout:
        return
    key = frappe.db.get_value(
        REQUEST,
        dict(
            company=bill.company,
            account=bill.name,
            checkout=notice.checkout,
            merchant=notice.merchant,
        ),
        for_update=True,
    )
    if not key:
        return
    row = frappe.db.get_value(
        REQUEST,
        key,
        [
            "amount_kes",
            "transaction_id",
            "status",
            "owner",
            "invoice",
            "sales_order",
            "payment_request",
        ],
        as_dict=True,
        for_update=True,
    )
    if notice.transaction:
        proof = f"{bill.environment}-{bill.shortcode}-{notice.transaction.upper()}"
        if frappe.db.exists("Weft Provider Evidence", proof):
            frappe.db.set_value("Weft Provider Evidence", proof, "needs_check", 1)
    if row.status in ("Verified", "Paid"):
        return
    from .live import changed

    changed(row)
    if notice.code != "0":
        if row.status == "Reported":
            frappe.db.set_value(REQUEST, key, dict(status="Conflict", next_check=None))
        if row.status in ("Pending", "Needs reconciliation"):
            frappe.db.set_value(
                REQUEST,
                key,
                dict(
                    status="Reported cancellation" if notice.code == "1032" else "Reported failure",
                    diagnostic="Result " + notice.code,
                ),
            )
        return
    if (
        row.status in ("Conflict", "Failed", "Reported failure", "Reported cancellation")
        or (row.transaction_id and row.transaction_id != notice.transaction)
        or Decimal(row.amount_kes) != notice.amount
    ):
        frappe.db.set_value(REQUEST, key, dict(status="Conflict", next_check=None))
        return
    frappe.db.set_value(
        REQUEST, key, dict(status="Reported", transaction_id=notice.transaction, next_check=None)
    )
