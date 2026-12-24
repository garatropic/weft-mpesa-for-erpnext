"""Retain receipt-level links when ERPNext consolidates payments by mode."""

from decimal import Decimal

import frappe

from .controls import CLAIM


def link(doc, method=None):
    differences = {
        r.mode_of_payment: format(Decimal(str(r.difference or 0)), ".2f")
        for r in doc.payment_reconciliation
    }
    for kind, field, ref in (
        ("POS Invoice", "pos_transactions", "pos_invoice"),
        ("POS Invoice", "pos_invoices", "pos_invoice"),
        ("Sales Invoice", "sales_invoices", "sales_invoice"),
    ):
        sales = [r.get(ref) for r in doc.get(field) or []]
        for start in range(0, len(sales), 100):
            rows = frappe.get_all(
                CLAIM,
                filters=dict(
                    company=doc.company,
                    profile=doc.pos_profile,
                    sale_type=kind,
                    sale=["in", sales[start : start + 100]],
                    status="Completed",
                ),
                fields=["name", "mode"],
                limit_page_length=0,
            )
            groups = {}
            for row in rows:
                groups.setdefault(row.mode, []).append(row.name)
            for mode, keys in groups.items():
                frappe.db.set_value(
                    CLAIM,
                    dict(company=doc.company, name=["in", keys]),
                    dict(closing_entry=doc.name, shift_difference=differences.get(mode)),
                )


def unlink(doc, method=None):
    frappe.db.set_value(
        CLAIM,
        dict(company=doc.company, closing_entry=doc.name),
        dict(closing_entry=None, shift_difference=None),
    )
