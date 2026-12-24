"""Only loaded in the disposable Desk container, never installed with the app."""

from unittest.mock import patch

import frappe
from frappe.app import serve

from weft_mpesa.daraja.express import Prompt

SITE = "weft-smoke.localhost"
frappe.init(site=SITE)
frappe.connect()
if not frappe.conf.allow_tests or not frappe.db.exists("Company", "Weft Sample"):
    raise RuntimeError("Expected an isolated test site")
frappe.destroy()


def prompt(credentials, phone, amount, reference, callback):
    if amount not in (6000, 200):
        raise ValueError("Unexpected test amount")
    return Prompt("Pending", f"CHK{amount}", f"MID{amount}")


with patch("weft_mpesa.stk_service.request_prompt", prompt):
    serve(site=SITE, no_reload=True)
