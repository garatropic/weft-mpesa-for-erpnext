"""Finish the native ERPNext wizard on the empty, disposable smoke site only."""

import frappe
from frappe.desk.page.setup_wizard.setup_wizard import setup_complete
from frappe.utils import today


def initialize():
    if (
        frappe.local.site != "weft-smoke.localhost"
        or not frappe.conf.allow_tests
        or frappe.db.a_row_exists("Company")
    ):
        raise RuntimeError("Expected an empty smoke site")
    year = today()[:4]
    setup_complete(
        dict(
            currency="KES",
            full_name="Weft Test",
            company_name="Weft Sample",
            company_abbr="WS",
            industry="Manufacturing",
            country="Kenya",
            timezone="Africa/Nairobi",
            language="en",
            fy_start_date=f"{year}-01-01",
            fy_end_date=f"{year}-12-31",
            email="weft-test@example.com",
            company_tagline="Testing",
            chart_of_accounts="Standard",
        )
    )
    if not frappe.db.exists("Company", "Weft Sample"):
        raise RuntimeError("Synthetic setup failed")
