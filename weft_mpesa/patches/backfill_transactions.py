"""Idempotent keyset scan of retained evidence after the register schema is installed."""

import frappe

from weft_mpesa.transactions import flag_conflict, from_check, from_notice, from_verified, record


def rows(doctype):
    after = ""
    while True:
        batch = frappe.get_all(
            doctype,
            filters={"name": [">", after]},
            fields=["*"],
            order_by="name asc",
            limit_page_length=200,
        )
        if not batch:
            return
        yield from batch
        after = batch[-1].name


def execute():
    for kind, project in (
        ("Weft Verified Receipt", from_verified),
        ("Weft Sandbox Notice", from_notice),
        ("Weft Transaction Check", from_check),
    ):
        for row in rows(kind):
            record(project(row), row.get("answered") or row.creation)
    for event in rows("Weft Receipt Event"):
        if event.outcome == "Conflict":
            bill = frappe.db.get_value(
                "Weft M-Pesa Account", event.paybill, ["environment", "shortcode"], as_dict=True
            )
            if bill:
                flag_conflict(bill.environment, bill.shortcode, event.transaction_id)
