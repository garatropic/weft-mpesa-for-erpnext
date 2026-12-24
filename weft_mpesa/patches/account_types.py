import frappe

from weft_mpesa.configuration import BILL


def execute():
    account = frappe.qb.DocType(BILL)
    frappe.qb.update(account).set(account.account_type, "Paybill").where(
        account.account_type.isnull() | (account.account_type == "")
    ).run()
