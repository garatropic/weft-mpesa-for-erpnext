"""Exercise the guest boundary against native, synthetic records."""

import json
import unittest
from decimal import Decimal
from unittest.mock import patch

import frappe
from werkzeug.wrappers import Request

from weft_mpesa import callbacks
from weft_mpesa.daraja.evidence import Receipt, Verdict
from weft_mpesa.receipts import verify_c2b_notice

from .fixtures import company, mode, paybill, sales_documents, settings

INBOX = "Weft Sandbox Notice"


class TestSandboxCallbacks(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("weft_mpesa.activation.active", return_value=True))
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.owner = company("CB")
        self.settings = settings(self.owner, paused=0)
        self.bill = paybill(self.owner, mode(self.owner))
        self.data = dict(
            BusinessShortCode=self.bill.shortcode,
            TransID="TEST0001",
            TransAmount="10.00",
            BillRefNumber="UNKNOWN",
            MSISDN="discard-me",
        )
        self.secret = "a" * 64
        self.enterContext(
            patch.dict(
                frappe.conf,
                weft_sandbox_ingress=self.secret,
                weft_sandbox_c2b=self.bill.name,
                weft_sandbox_stk=self.bill.name,
                weft_sandbox_validation=1,
            )
        )
        self.receipts = frappe.db.count("Weft Verified Receipt")
        self.before = frappe.db.count("Payment Entry")

    def send(self, handler, payload, *, secret=None):
        frappe.set_user("Guest")
        request = Request.from_values(
            path=f"/api/method/weft_mpesa.callbacks.{handler.__name__}",
            method="POST",
            data=json.dumps(payload),
            content_type="application/json",
            headers={"X-Weft-Ingress": secret or self.secret},
        )
        with patch.object(frappe, "request", request, create=True):
            response = handler()
        self.assertNotIn("discard-me", response.get_data(as_text=True))
        self.assertEqual(frappe.db.count("Payment Entry"), self.before)
        self.assertEqual(frappe.db.count("Weft Verified Receipt"), self.receipts)
        return response.status_code, response.get_json()["ResultCode"]

    def test_guest_routes_require_their_own_capability(self):
        for handler in (
            callbacks.validation,
            callbacks.confirmation,
            callbacks.stk,
            callbacks.status_result,
            callbacks.status_timeout,
        ):
            with self.subTest(handler=handler.__name__):
                self.assertEqual(self.send(handler, self.data, secret="b" * 64)[0], 403)
        # A valid legacy proxy secret must never authorize a status response.
        for handler in (callbacks.status_result, callbacks.status_timeout):
            self.assertEqual(self.send(handler, self.data)[0], 403)
        self.assertFalse(frappe.db.exists(INBOX, dict(transaction_id=self.data["TransID"])))

    def test_validation(self):
        buyer, invoice, _ = sales_documents(self.owner)
        invoice.submit()
        ref = frappe.get_doc(
            dict(
                doctype="Weft Payment Reference",
                company=self.owner.name,
                customer=buyer.name,
                invoice=invoice.name,
            )
        ).insert()
        valid = dict(self.data, BillRefNumber=ref.payment_reference)
        send = callbacks.validation
        self.assertEqual(self.send(send, valid, secret="wrong")[0], 403)
        for secret in ("a" * 32, "x" * 64):
            with patch.dict(frappe.conf, weft_sandbox_ingress=secret):
                self.assertEqual(self.send(send, valid, secret=secret)[0], 403)
        self.assertEqual(self.send(send, valid), (200, "0"))
        with patch.object(callbacks, "monotonic", side_effect=[0, 7]):
            self.assertEqual(self.send(send, valid), (200, "C2B00016"))
        for body, code in (
            (self.data, "C2B00012"),
            ({}, "C2B00016"),
            (dict(valid, BusinessShortCode="123456"), "C2B00015"),
            (dict(valid, TransAmount=False), "C2B00016"),
            (dict(valid, TransAmount="150001"), "C2B00013"),
        ):
            self.assertEqual(self.send(send, body), (200, code))
        with patch.dict(frappe.conf, weft_sandbox_validation=0):
            self.assertEqual(self.send(send, valid)[1], "C2B00016")
        frappe.db.set_value(self.settings.doctype, self.settings.name, "paused", 1)
        self.assertEqual(self.send(send, valid)[1], "C2B00016")
        self.assertEqual(frappe.db.count(INBOX), 0)

    def test_foreign_company_reference_cannot_authorize_validation(self):
        other = company("D")
        buyer, invoice, _ = sales_documents(other)
        invoice.submit()
        ref = frappe.get_doc(
            dict(
                doctype="Weft Payment Reference",
                company=other.name,
                customer=buyer.name,
                invoice=invoice.name,
            )
        ).insert()
        data = dict(self.data, BillRefNumber=ref.payment_reference)
        self.assertEqual(self.send(callbacks.validation, data), (200, "C2B00012"))
        self.assertEqual(frappe.db.count(INBOX), 0)

    def test_production_mapping_and_wrong_shortcode_are_inaccessible(self):
        settings(self.owner, environment="Production")
        live = paybill(
            self.owner,
            frappe.get_doc("Mode of Payment", self.bill.mode_of_payment),
            environment="Production",
        )
        with patch.dict(frappe.conf, weft_sandbox_c2b=live.name, weft_sandbox_stk=live.name):
            self.assertEqual(self.send(callbacks.confirmation, self.data)[0], 400)
            result = dict(CheckoutRequestID="C1", MerchantRequestID="M1", ResultCode=1032)
            self.assertEqual(self.send(callbacks.stk, {"Body": {"stkCallback": result}})[0], 400)
        wrong = dict(self.data, BusinessShortCode="123456")
        self.assertEqual(self.send(callbacks.confirmation, wrong)[0], 400)
        self.assertEqual(frappe.db.count(INBOX), 0)

    def test_timeout_then_late_confirmation(self):
        with (
            patch.object(callbacks, "validation_decision", side_effect=TimeoutError),
            patch.object(frappe.db, "rollback"),
        ):
            self.assertEqual(self.send(callbacks.validation, self.data), (200, "C2B00016"))
        self.assertEqual(frappe.db.count(INBOX), 0)
        frappe.db.set_value(self.settings.doctype, self.settings.name, "paused", 1)
        self.assertEqual(self.send(callbacks.confirmation, self.data), (200, "0"))
        self.assertEqual(frappe.db.count(INBOX), 1)

    def test_missing_reference_needs_independent_evidence(self):
        data = dict(self.data, BillRefNumber="")
        self.assertEqual(self.send(callbacks.validation, data)[1], "C2B00012")
        self.assertEqual(self.send(callbacks.confirmation, data), (200, "0"))
        name = frappe.db.get_value(INBOX, {"transaction_id": data["TransID"]})
        with self.assertRaises(frappe.PermissionError):
            verify_c2b_notice(name, lookup=lambda *_: None)
        frappe.set_user("Administrator")
        self.assertEqual(
            verify_c2b_notice(name, lookup=lambda *_: None).verdict, Verdict.INCONCLUSIVE
        )
        self.assertEqual(frappe.db.count("Weft Verified Receipt"), self.receipts)
        proof = Receipt("sandbox", "TEST0001", self.bill.shortcode, Decimal(10), "")
        result = verify_c2b_notice(name, lookup=lambda *_: proof)
        self.assertEqual(result.verdict, Verdict.VERIFIED)
        self.assertEqual(
            frappe.db.get_value("Weft Receipt Event", {"receipt": result.receipt}, "outcome"),
            "Awaiting matching",
        )
        self.assertEqual(frappe.db.count("Payment Entry"), self.before)

    def test_confirmation(self):
        frappe.db.set_value(self.settings.doctype, self.settings.name, "paused", 1)
        for amount in ("10", "10.00", "11"):
            self.assertEqual(
                self.send(callbacks.confirmation, dict(self.data, TransAmount=amount)), (200, "0")
            )
        self.assertEqual(frappe.db.count(INBOX), 2)
        self.assertFalse(frappe.has_permission(INBOX, "read"))
        self.assertNotIn("discard-me", str(frappe.get_all(INBOX, fields=["*"])))
        with (
            patch.object(callbacks, "retain", side_effect=TimeoutError),
            patch.object(frappe.db, "rollback") as rollback,
        ):
            self.assertEqual(self.send(callbacks.confirmation, self.data)[0], 503)
            rollback.assert_called_once()

    def test_stk(self):
        for code in (1032, 1037, 0, 0, 1032):
            result = dict(CheckoutRequestID="C1", MerchantRequestID="M1", ResultCode=code)
            if code == 0:
                result["CallbackMetadata"] = dict(
                    Item=[
                        dict(Name="Amount", Value=10),
                        dict(Name="MpesaReceiptNumber", Value="TEST0002"),
                    ]
                )
            self.assertEqual(
                self.send(callbacks.stk, dict(Body=dict(stkCallback=result))), (200, "0")
            )
        self.assertEqual(frappe.db.count(INBOX), 3)

    def test_generated_paths(self):
        from urllib.parse import urlsplit

        from weft_mpesa.paybill_setup import destinations

        with patch.dict(
            frappe.conf, host_name="https://erp.example.org", encryption_key="synthetic"
        ):
            urls = destinations(self.bill)
            self.assertTrue(urls["confirmation"].startswith("https://erp.example.org/"))
            path = urlsplit(urls["confirmation"]).path
            frappe.set_user("Guest")
            for route, expected in (
                (path + "1", 403),
                (urlsplit(urls["validation"]).path, 403),
                (path, 200),
            ):
                request = Request.from_values(
                    path=route,
                    method="POST",
                    content_type="application/json",
                    data=json.dumps(self.data),
                )
                with patch.object(frappe, "request", request, create=True):
                    self.assertEqual(callbacks.confirmation().status_code, expected)
            self.assertEqual(frappe.db.count(INBOX), 1)

    def test_buy_goods_validation_and_capture(self):
        owner = company("TG")
        settings(owner, paused=0)
        till = paybill(owner, mode(owner), "765432", account_type="Till")
        payload = dict(
            self.data,
            BusinessShortCode=till.shortcode,
            TransactionType="Buy Goods",
            BillRefNumber=None,
        )
        self.assertEqual(self.send(callbacks.confirmation, payload)[0], 400)
        with patch.dict(frappe.conf, weft_sandbox_c2b=till.name):
            self.assertEqual(self.send(callbacks.validation, payload), (200, "0"))
            self.assertEqual(self.send(callbacks.confirmation, payload), (200, "0"))
            self.assertEqual(
                self.send(callbacks.confirmation, dict(payload, TransactionType="Pay Bill"))[0], 400
            )
            self.assertEqual(frappe.db.count(INBOX, {"paybill": till.name}), 1)
