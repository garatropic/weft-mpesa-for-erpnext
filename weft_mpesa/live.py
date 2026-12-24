"""Send invalidations to authorized document rooms after transaction commit."""

import frappe


def changed(request):
    for field, kind in (
        ("invoice", "Sales Invoice"),
        ("sales_order", "Sales Order"),
        ("payment_request", "Payment Request"),
    ):
        if request.get(field):
            frappe.publish_realtime(
                "weft.refresh", {}, doctype=kind, docname=request.get(field), after_commit=True
            )
    if request.owner and request.owner != "Guest":
        frappe.publish_realtime("weft.payment.changed", {}, user=request.owner, after_commit=True)
