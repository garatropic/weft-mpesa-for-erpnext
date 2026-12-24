"""Installed apps may narrow a verified proposal, never select its amount or destination."""

import frappe

from .configuration import authorized
from .policies.dimensions import DIMENSIONS, valid_dimensions


def dimensions(company, customer, receipt, invoice):
    """Evaluate `weft_payment_rules` hooks and return validated Cost Center / Project overrides, or None on conflict."""
    result = {}
    for path in frappe.get_hooks("weft_payment_rules", []):
        try:
            values = frappe.get_attr(path)(
                company=company, customer=customer, receipt=receipt, invoice=invoice
            )
        except Exception:
            return None
        if not valid_dimensions(values, result):
            return None
        for field, name in values.items():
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
