"""A synthetic posting, approval and pending retry across a beta migration."""

import json
import sys
from pathlib import Path

import frappe

import weft_mpesa
from weft_mpesa import posting
from weft_mpesa.receipts import RECEIPT
from weft_mpesa.tests.test_posting import TestPosting

STATE = Path("/tmp/upgrade.json")


def seed():
    assert weft_mpesa.__version__ in ("0.0.1", "1.0.0b1", "1.0.0b2")
    Path("/tmp/base-version").write_text(weft_mpesa.__version__)
    case = TestPosting()
    case.setUp()
    case.bill.consumer_secret = "synthetic-only"
    case.bill.save()
    key = case.receive("150")
    posting.process(key)
    frappe.db.set_value(case.settings.doctype, case.settings.name, "posting", "Review first")
    held = case.receive("100", "PENDING1")
    posting.process(held)
    retry = case.receive("100", "RETRY1")
    frappe.db.commit()
    entry = frappe.db.get_value("Weft Posting", key, "entry")
    STATE.write_text(json.dumps([key, held, retry, case.invoice.name, case.bill.name, entry]))


def verify(expected_version):
    assert weft_mpesa.__version__ == expected_version
    key, held, retry, invoice, bill, entry = json.loads(STATE.read_text())
    account = frappe.get_doc("Weft M-Pesa Account", bill)
    assert account.get_password("consumer_secret") == "synthetic-only"
    assert all(frappe.db.exists(RECEIPT, name) for name in (key, held, retry))
    posting.process(key)
    assert entry and frappe.db.get_value("Weft Posting", key, "entry") == entry
    assert frappe.db.get_value("Weft Posting", held, "status") == "Awaiting approval"
    assert frappe.db.get_value("Weft Posting", retry, "retry_at")
    assert frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount") == 350
    assert frappe.db.count("Payment Entry", {"name": entry, "docstatus": 1}) == 1
    print(f"Verified payment history on {expected_version}")


if __name__ == "__main__":
    action = sys.argv[1]
    frappe.init(site="rollback.localhost" if action == "rollback" else "weft-smoke.localhost")
    frappe.connect()
    try:
        assert frappe.conf.allow_tests and frappe.db.exists("Company", "Weft Sample")
        if action == "seed":
            seed()
        else:
            verify({"verify": "1.0.0b3", "rollback": Path("/tmp/base-version").read_text()}[action])
    finally:
        frappe.destroy()
