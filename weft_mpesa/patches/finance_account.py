"""Backfill the finance queue index without changing historical decisions."""

import frappe


def execute():
    posting = frappe.qb.DocType("Weft Posting")
    receipt = frappe.qb.DocType("Weft Verified Receipt")
    cursor = ""
    while rows := (
        frappe.qb.from_(posting)
        .join(receipt)
        .on((receipt.name == posting.receipt) & (receipt.company == posting.company))
        .select(posting.name, receipt.paybill)
        .where((posting.name > cursor) & posting.finance_account.isnull())
        .orderby(posting.name)
        .limit(500)
        .run()
    ):
        for name, account in rows:
            frappe.db.set_value(
                "Weft Posting", name, "finance_account", account, update_modified=False
            )
        cursor = rows[-1][0]
