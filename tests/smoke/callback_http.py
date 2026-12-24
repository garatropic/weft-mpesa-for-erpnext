"""Exercise real routing and guest dispatch on a disposable site without networking."""

from urllib.parse import urlsplit

import frappe
from frappe.app import application
from werkzeug.test import Client

from weft_mpesa.tests.fixtures import company, mode, paybill, settings

SITE = "weft-smoke.localhost"


def routes():
    frappe.init(site=SITE)
    frappe.connect()
    try:
        assert frappe.conf.allow_tests and frappe.db.exists("Company", "Weft Sample")
        owner = company("WEB")
        settings(owner)
        bill = paybill(owner, mode(owner), "987654", callback_base_url="https://erp.example.org")
        bill.onload()
        frappe.db.commit()
        return bill.get_onload("callback_urls")
    finally:
        frappe.destroy()


def run():
    urls = routes()
    client = Client(application, use_cookies=False)
    data = dict(
        BusinessShortCode="987654", TransID="TESTHTTP1", TransAmount="10", BillRefNumber="TEST"
    )
    path = urlsplit(urls["confirmation"]).path
    base = "https://" + SITE
    assert client.post(path + "x", base_url=base, json=data).status_code == 403
    response = client.post(path, base_url=base, json=dict(data, cmd="frappe.ping"))
    assert response.status_code == 400
    for _ in range(2):
        result = client.post(path, base_url=base, json=data)
        assert result.status_code == 200 and result.get_json()["ResultCode"] == "0"
    frappe.init(site=SITE)
    frappe.connect()
    try:
        assert frappe.db.count("Weft Sandbox Notice", {"transaction_id": "TESTHTTP1"}) == 1
    finally:
        frappe.destroy()
    print("Generated callback HTTP delivery and replay passed.")


if __name__ == "__main__":
    run()
