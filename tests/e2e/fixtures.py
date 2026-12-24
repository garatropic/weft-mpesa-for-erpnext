"""Synthetic inputs for an isolated smoke project. Never expose fixture operations to Desk."""

import json
import sys
from dataclasses import replace
from decimal import Decimal

import frappe
from frappe.utils import today
from frappe.utils.password import update_password

from weft_mpesa import activation, evidence_match, posting
from weft_mpesa.callback_store import retain
from weft_mpesa.controls import ACCESS
from weft_mpesa.daraja.callbacks import Notice
from weft_mpesa.daraja.evidence import Receipt
from weft_mpesa.policies.reconciliation import HEADER
from weft_mpesa.receipts import verify_and_store
from weft_mpesa.tests.fixtures import company, mode, operator, paybill, sales_document, settings
from weft_mpesa.transactions import Payment


def seed():
    reviewer = operator("reviewdesk")
    update_password(reviewer.name, "desk-test-only")
    owner = company("WEB")
    config = settings(
        owner,
        paused=0,
        approval_policy="Single approver",
        payer_phone="Authorized override",
        c2b="Disabled",
        manual_verification=1,
    )
    bill = paybill(
        owner,
        mode(owner),
        "876543",
        passkey="sample",
        consumer_key="sample",
        consumer_secret="sample",
        callback_base_url="https://erp.example.org",
    )
    checks = activation.checks(bill, config)
    state = activation.state(bill)
    state.update(passed=checks, active=activation.version(bill, config, checks))
    frappe.db.set_value(bill.doctype, bill.name, "activation_state", json.dumps(state))
    frappe.get_doc(
        doctype=ACCESS,
        actor=frappe.session.user,
        company=owner.name,
        account=bill.name,
        can_view=1,
        can_prompt=1,
        can_approve=1,
        allow_order=1,
        identity_type="Individual",
    ).insert()
    _, invoice = sales_document(owner, suffix="-WEB")
    invoice.items[0].rate = 10000
    invoice.items[0].price_list_rate = 10000
    invoice.save()
    invoice.submit()
    _, order = sales_document(owner, "Sales Order", "-ORDER")
    order.submit()
    setup = company("SET")
    settings(setup)
    account = paybill(setup, mode(setup), "765432")
    recon = company("REC")
    settings(recon)
    bank = paybill(recon, mode(recon), "765431")
    import secrets
    from datetime import timedelta

    from weft_mpesa.payment_links import LINK
    from weft_mpesa.payment_replay import digest
    from weft_mpesa.receipt_records import append_record

    customer, linked = sales_document(owner, suffix="-LINK")
    linked.submit()
    request = frappe.get_doc(
        doctype="Payment Request",
        company=owner.name,
        payment_request_type="Inward",
        party_type="Customer",
        party=customer.name,
        currency="KES",
        party_account_currency="KES",
        grand_total=300,
        mute_email=1,
        reference_doctype="Sales Invoice",
        reference_name=linked.name,
    ).insert()
    request.submit()
    key = secrets.token_hex(24)
    append_record(
        LINK,
        key,
        company=owner.name,
        account=bill.name,
        invoice=linked.name,
        payment_request=request.name,
        expires=frappe.utils.now_datetime() + timedelta(days=1),
    )
    return dict(
        company=owner.name,
        token=key + "." + digest("payment-link", frappe.local.site, key),
        invoice=invoice.name,
        order=order.name,
        account=account.name,
        bank=bank.name,
        csv=HEADER + "\n765431,WEBBANK1,2026-01-01,Payment,25.10,INV1",
    )


def verify_bank():
    claim = Receipt("sandbox", "WEBBANK1", "765431", Decimal("25.10"), "INV1")
    return verify_and_store(claim, lookup=lambda *_: replace(claim)).receipt


def settle(kind):
    order = kind == "order"
    amount = "200" if order else "6000"
    row = frappe.get_doc("Weft STK Request", {"checkout": "CHK" + amount})
    code = "WEBPAY" + amount
    proof = Payment(
        row.company, row.account, "Sandbox", "876543", code, amount + ".00", row.reference, "Pull"
    )
    notice = Notice(code, Decimal(amount), checkout=row.checkout, merchant=row.merchant)
    bill = frappe.get_doc("Weft M-Pesa Account", row.account)
    retain(bill, notice)
    assert not row.reload().receipt_key
    evidence_match.observe(proof)
    retain(bill, notice)
    assert row.reload().receipt_key
    posting.process(row.receipt_key)
    return row.receipt_key


def checkout():
    from weft_mpesa.tests.checkout_fixture import checkout_sale

    kind = "POS Invoice"
    if frappe.get_meta("Sales Invoice").has_field("is_created_using_pos"):
        kind = frappe.db.get_single_value("POS Settings", "invoice_type")
    bill, sale, _, key = checkout_sale(kind)
    return dict(sale=sale.name, kind=sale.doctype, account=bill.name, receipt=key)


def refund():
    owner = company("RFD")
    settings(owner, approval_policy="Single approver", manual_verification=1)
    bill = paybill(owner, mode(owner), "765433")
    customer, invoice = sales_document(owner, suffix="-REFUND")
    invoice.submit()
    ref = frappe.get_doc(
        doctype="Weft Payment Reference",
        company=owner.name,
        invoice=invoice.name,
        customer=customer.name,
    ).insert()
    claim = Receipt("sandbox", "FINPAY1", bill.shortcode, Decimal("700"), ref.payment_reference)
    key = verify_and_store(claim, lookup=lambda *_: replace(claim)).receipt
    posting.process(key)
    entry = frappe.db.get_value("Weft Posting", key, "entry")
    proof = frappe.get_doc(
        doctype="File",
        file_name="proof.txt",
        content="Synthetic evidence",
        is_private=1,
        attached_to_doctype="Payment Entry",
        attached_to_name=entry,
    ).insert()
    return dict(proof=proof.name, receipt=key, entry=entry, day=today())


def run(action):
    frappe.init(site="weft-smoke.localhost")
    frappe.connect()
    try:
        if not frappe.conf.allow_tests or not frappe.db.exists("Company", "Weft Sample"):
            raise RuntimeError("Expected the synthetic smoke site")
        result = {
            "seed": seed,
            "invoice": lambda: settle("invoice"),
            "order": lambda: settle("order"),
            "bank": verify_bank,
            "pos": checkout,
            "refund": refund,
        }[action]()
        frappe.db.commit()
        print(json.dumps(result))
    finally:
        frappe.destroy()


if __name__ == "__main__":
    run(sys.argv[1])
