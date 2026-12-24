"""A site may serve one collection environment. Production needs account opt-in."""

import frappe


def selected():
    return (
        "Production"
        if frappe.conf.get("weft_production_site") == frappe.local.site and frappe.local.site
        else "Sandbox"
    )


def provisioned(bill, capability="collections"):
    if bill.environment != selected():
        return False
    if bill.environment == "Sandbox":
        return True
    if frappe.conf.get("pause_scheduler") and frappe.conf.get("mute_emails"):
        return False
    grants = frappe.conf.get("weft_production_accounts")
    grant = grants.get(bill.name) if isinstance(grants, dict) else None
    return bool(
        isinstance(grant, dict)
        and grant.get("shortcode") == bill.shortcode
        and grant.get("company") == bill.company
        and grant.get(capability) is True
    )
