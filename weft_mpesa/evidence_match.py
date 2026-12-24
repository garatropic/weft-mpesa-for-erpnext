"""Join independently confirmed provider pulls to durable notices in either order."""

from decimal import Decimal
from html import escape, unescape

import frappe

from .configuration import authorized
from .daraja.evidence import Receipt
from .receipt_records import append_record
from .receipts import verify_and_store
from .transactions import REGISTER, flag_conflict

PROOF = "Weft Provider Evidence"
REQUEST = "Weft STK Request"


def observe(payment):
    facts = dict(
        company=payment.company,
        paybill=payment.paybill,
        shortcode=payment.shortcode,
        transaction_id=payment.code.upper(),
        amount_kes=payment.amount,
        payment_reference=escape(payment.reference, quote=False),
    )
    current = frappe.db.get_value(PROOF, payment.name, list(facts), as_dict=True, for_update=True)
    if not current:
        append_record(PROOF, payment.name, **facts, needs_check=1)
    elif any((current[k] or "") != v for k, v in facts.items()):
        flag_conflict(payment.environment, payment.shortcode, payment.code)
        return
    match(payment.name)
    frappe.db.set_value(PROOF, payment.name, "needs_check", 1)


def wake(payment):
    if payment and frappe.db.exists(PROOF, payment.name):
        frappe.db.set_value(PROOF, payment.name, "needs_check", 1)


def dispatch():
    for key in frappe.get_all(
        PROOF, filters=dict(needs_check=1), pluck="name", limit_page_length=50
    ):
        frappe.enqueue(
            "weft_mpesa.evidence_match.match", key=key, job_id="proof-" + key, deduplicate=True
        )


def _request(proof):
    matches = frappe.get_all(
        REQUEST,
        filters=dict(
            company=proof.company, account=proof.paybill, transaction_id=proof.transaction_id
        ),
        pluck="name",
        limit_page_length=2,
    )
    if len(matches) != 1:
        return None
    req = authorized(REQUEST, matches[0], lock=True)
    if (
        req.status != "Reported"
        or not req.checkout
        or not req.merchant
        or not frappe.db.exists(
            "Weft Sandbox Notice",
            dict(
                channel="STK",
                paybill=proof.paybill,
                checkout_id=req.checkout,
                merchant_id=req.merchant,
                result_code="0",
                transaction_id=proof.transaction_id,
            ),
        )
    ):
        return None
    return req


def match(key: str):
    proof = authorized(PROOF, key)
    account = authorized("Weft M-Pesa Account", proof.paybill, lock=True)
    if (
        account.company != proof.company
        or account.shortcode != proof.shortcode
        or not key.startswith(account.environment + "-")
    ):
        raise frappe.PermissionError
    frappe.db.set_value(PROOF, key, "needs_check", 0)
    row = frappe.db.get_value(
        REGISTER,
        key,
        ["status", "sources", "company", "paybill", "amount_kes", "payment_reference"],
        as_dict=True,
        for_update=True,
    )
    if (
        not row
        or row.status != "Reported"
        or (row.company, row.paybill) != (proof.company, proof.paybill)
    ):
        return
    sources = set(row.sources.split(", "))
    req = _request(proof) if "STK" in sources else _lookup_request(proof)
    if ("STK" in sources and not req) or not (req or "C2B" in sources):
        return
    reference = unescape(row.payment_reference or "")
    final = Receipt(
        account.environment.lower(),
        proof.transaction_id,
        proof.shortcode,
        Decimal(proof.amount_kes),
        unescape(proof.payment_reference or ""),
    )
    if req and (
        Decimal(req.amount_kes) != final.amount
        or (final.reference and final.reference != req.reference)
    ):
        flag_conflict(account.environment, proof.shortcode, proof.transaction_id)
        frappe.db.set_value(REQUEST, req.name, "status", "Conflict")
        return
    claim = Receipt(
        account.environment.lower(),
        proof.transaction_id,
        proof.shortcode,
        Decimal(row.amount_kes),
        reference or (req.reference if req and final.reference else ""),
    )
    result = verify_and_store(claim, lookup=lambda *_: final)
    if req and result.receipt and result.verdict.value == "verified":
        frappe.db.set_value(
            REQUEST,
            req.name,
            dict(
                status="Verified",
                transaction_id=proof.transaction_id,
                receipt_key=result.receipt,
                next_check=None,
            ),
        )
        from .live import changed

        changed(req)


def wake_lookup(request):
    keys = frappe.get_all(
        PROOF,
        filters=dict(
            paybill=request.account, company=request.company, payment_reference=request.reference
        ),
        pluck="name",
        limit_page_length=2,
    )
    if len(keys) == 1:
        frappe.db.set_value(PROOF, keys[0], "needs_check", 1)


def _lookup_request(proof):
    """A status alone has no receipt. Require a unique exact reference in both sources."""
    if not proof.payment_reference:
        return None
    requests = frappe.get_all(
        REQUEST,
        filters=dict(
            account=proof.paybill, company=proof.company, reference=proof.payment_reference
        ),
        pluck="name",
        limit_page_length=2,
    )
    proofs = frappe.get_all(
        PROOF,
        filters=dict(
            paybill=proof.paybill, company=proof.company, payment_reference=proof.payment_reference
        ),
        pluck="name",
        limit_page_length=2,
    )
    if len(requests) != 1 or proofs != [proof.name]:
        return None
    req = authorized(REQUEST, requests[0], lock=True)
    if (
        req.status == "Reported"
        and req.check_result == "reported_success"
        and req.merchant
        and req.checkout
        and not req.transaction_id
        and req.reference == proof.payment_reference
        and req.creation <= proof.creation
    ):
        return req
    return None
