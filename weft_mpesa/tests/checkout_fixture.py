"""Native checkout and isolation tests on a disposable ERPNext site."""

from dataclasses import replace
from decimal import Decimal

import frappe
from frappe.utils import now_datetime, today

from weft_mpesa.controls import ACCESS
from weft_mpesa.daraja.evidence import Receipt
from weft_mpesa.receipts import verify_and_store

from .fixtures import company, ledger, mode, paybill, sales_document, settings


def checkout_sale(kind="POS Invoice"):
    """Native draft, access grant and verified receipt for a single sale."""
    owner = company("PS")
    settings(owner, paused=0)
    payment = mode(owner)
    bill = paybill(owner, payment, shared_account=1)
    customer, invoice = sales_document(owner)
    warehouse = frappe.db.get_value("Warehouse", dict(company=owner.name, is_group=0))
    profile = frappe.get_doc(
        dict(
            doctype="POS Profile",
            name="Weft checkout",
            company=owner.name,
            currency="KES",
            cost_center=owner.cost_center,
            warehouse=warehouse,
            customer=customer.name,
            selling_price_list=invoice.selling_price_list,
            territory=customer.territory,
            income_account=owner.default_income_account,
            expense_account=owner.default_expense_account,
            write_off_account=owner.write_off_account,
            write_off_cost_center=owner.cost_center,
            payments=[dict(mode_of_payment=payment.name, default=1)],
        )
    ).insert()
    frappe.get_doc(
        dict(
            doctype="POS Opening Entry",
            period_start_date=now_datetime(),
            posting_date=today(),
            user=frappe.session.user,
            pos_profile=profile.name,
            company=owner.name,
            balance_details=[dict(mode_of_payment=payment.name, opening_amount=0)],
        )
    ).submit()
    sale = frappe.get_doc(
        dict(
            doctype=kind,
            is_created_using_pos=int(kind == "Sales Invoice"),
            company=owner.name,
            is_pos=1,
            pos_profile=profile.name,
            customer=customer.name,
            currency="KES",
            conversion_rate=1,
            price_list_currency="KES",
            plc_conversion_rate=1,
            posting_date=today(),
            due_date=today(),
            selling_price_list=invoice.selling_price_list,
            items=[dict(item_code=invoice.items[0].item_code, qty=1, rate=500)],
            payments=[dict(mode_of_payment=payment.name, account=ledger(owner), amount=500)],
        )
    ).insert()
    grant = frappe.get_doc(
        dict(
            doctype=ACCESS,
            actor=frappe.session.user,
            company=owner.name,
            account=bill.name,
            profile=profile.name,
            can_view=1,
            can_claim=1,
            identity_type="Individual",
        )
    ).insert()
    evidence = Receipt("sandbox", "TESTCODE12", bill.shortcode, Decimal("550"), "")
    key = verify_and_store(evidence, lookup=lambda *_: replace(evidence)).receipt
    return bill, sale, grant, key
