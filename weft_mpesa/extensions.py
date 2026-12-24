"""Installed apps may narrow a verified proposal, never select its amount or destination."""

import frappe

from .configuration import authorized

DIMENSIONS = {"cost_center": "Cost Center", "project": "Project"}


def dimensions(company, customer, receipt, invoice):
    result = {}
    for path in frappe.get_hooks("weft_payment_rules", []):
        try:
            values = frappe.get_attr(path)(
                company=company, customer=customer, receipt=receipt, invoice=invoice
            )
        except Exception:
            return None
        if not isinstance(values, dict) or not values.keys() <= DIMENSIONS.keys():
            return None
        for field, name in values.items():
            if not isinstance(name, str) or not name or result.get(field, name) != name:
                return None
            try:
                record = authorized(DIMENSIONS[field], name, lock=True)
            except (frappe.DoesNotExistError, frappe.PermissionError):
                return None
            if record.company != company or record.get("disabled") or record.get("is_group"):
                return None
            if field == "project" and record.customer and record.customer != customer:
                return None
            result[field] = name
    return result
