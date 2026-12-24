"""Synthetic integration fixtures. Call only inside a rollback-protected Bench test."""

import frappe
from frappe.utils import add_days, today


def company(suffix):
    return frappe.get_doc(
        dict(
            doctype="Company",
            company_name=f"Weft Test {suffix}",
            abbr=f"WT{suffix}",
            country="Kenya",
            default_currency="KES",
            chart_of_accounts="Standard",
        )
    ).insert()


def ledger(owner):
    return frappe.db.get_value(
        "Account", dict(company=owner.name, account_type="Cash", is_group=0), "name"
    )


def sales_documents(owner, suffix=""):
    """Use native documents so party and account defaults come from ERPNext."""
    customer = frappe.get_doc(
        dict(
            doctype="Customer",
            customer_name="Weft Test Buyer" + suffix,
            customer_type="Individual",
            customer_group=frappe.db.get_value("Customer Group", {"is_group": 0}, "name"),
            territory=frappe.db.get_value("Territory", {"is_group": 0}, "name"),
        )
    ).insert()
    item = frappe.get_doc(
        dict(
            doctype="Item",
            item_code="WEFT-SERVICE" + suffix,
            item_name="Weft Test Service",
            item_group=frappe.db.get_value("Item Group", {"is_group": 0}, "name"),
            stock_uom="Nos",
            is_stock_item=0,
        )
    ).insert()

    def sale(kind):
        return frappe.get_doc(
            dict(
                doctype=kind,
                customer=customer.name,
                company=owner.name,
                currency="KES",
                conversion_rate=1,
                price_list_currency="KES",
                plc_conversion_rate=1,
                transaction_date=today(),
                posting_date=today(),
                due_date=add_days(today(), 7),
                delivery_date=add_days(today(), 7),
                items=[dict(item_code=item.name, qty=1, rate=500)],
            )
        ).insert()

    return customer, sale("Sales Invoice"), sale("Sales Order")


def settings(owner, **changes):
    from weft_mpesa.policies.settings import DEFAULTS

    values = dict(
        doctype="Weft Company Settings",
        company=owner.name,
        environment="Sandbox",
        **DEFAULTS,
    )
    return frappe.get_doc({**values, **changes}).insert()


def mode(owner):
    return frappe.get_doc(
        dict(
            doctype="Mode of Payment",
            mode_of_payment=f"Weft {owner.abbr}",
            type="Cash",
            enabled=1,
            accounts=[dict(company=owner.name, default_account=ledger(owner))],
        )
    ).insert()


def paybill(owner, payment, code="123460", **changes):
    values = dict(
        doctype="Weft M-Pesa Account",
        company=owner.name,
        environment="Sandbox",
        shortcode=code,
        mode_of_payment=payment.name,
        collection_account=ledger(owner),
    )
    return frappe.get_doc({**values, **changes}).insert()


def operator(name, role="Accounts Manager", scope=None):
    user = frappe.get_doc(
        dict(
            doctype="User",
            email=f"{name}@example.com",
            first_name=name,
            send_welcome_email=0,
            roles=[dict(role=role)],
        )
    ).insert()
    if scope:
        frappe.get_doc(
            dict(
                doctype="User Permission",
                user=user.name,
                allow="Company",
                for_value=scope.name,
                apply_to_all_doctypes=1,
            )
        ).insert()
    return user
