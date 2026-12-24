import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import frappe
from werkzeug.wrappers import Request

from weft_mpesa import callbacks
from weft_mpesa.daraja.transaction_status import Acknowledgment
from weft_mpesa.daraja.unit_transaction_status import sample
from weft_mpesa.status_checks import CHECK, verify_transaction

from .fixtures import company, mode, operator, paybill, settings


class TestStatusChecks(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        owner = company("TS")
        settings(owner)
        self.bill = paybill(
            owner,
            mode(owner),
            consumer_key="sample",
            consumer_secret="sample",
            initiator="testuser",
            security_credential="private-test-only",
            callback_base_url="https://payments.example.org",
        )
        self.provider = self.enterContext(
            patch(
                "weft_mpesa.status_checks.query", return_value=Acknowledgment("Pending", "C1", "O1")
            )
        )
        self.manager = operator("statusmanager", scope=owner)
        frappe.set_user(self.manager.name)

    def deliver(self, path, data, handler=callbacks.status_result):
        request = Request.from_values(
            path=urlsplit(path).path,
            method="POST",
            content_type="application/json",
            data=json.dumps(data),
        )
        frappe.set_user("Guest")
        with patch.object(frappe, "request", request, create=True):
            return handler().status_code

    def test_result_and_replay(self):
        counts = [frappe.db.count(t) for t in ("Weft Verified Receipt", "Payment Entry")]

        def submit():
            return verify_transaction(self.bill.name, "TEST0001", "100.01", "INV1")

        key = submit()
        self.assertEqual(key, submit())
        self.provider.assert_called_once()
        self.assertEqual(frappe.db.get_value(CHECK, key, "status"), "Pending")
        result, timeout = self.provider.call_args.args[-2:]
        self.assertNotIn("private-test-only", frappe.get_doc(CHECK, key).as_json())
        self.assertEqual(self.deliver(timeout, sample()), 403)
        wrong = sample()
        wrong["Result"]["ConversationID"] = "Other"
        self.assertEqual(self.deliver(result, wrong), 400)
        for _ in range(2):
            self.assertEqual(self.deliver(result, sample()), 200)
            self.assertEqual(frappe.db.get_value(CHECK, key, "status"), "Matched")
        conflict = sample()
        conflict["Result"]["ResultCode"] = 1
        self.assertEqual(self.deliver(result, conflict), 200)
        self.assertEqual(frappe.db.get_value(CHECK, key, "status"), "Conflict")
        self.assertEqual(
            frappe.db.get_value("Weft M-Pesa Transaction", {"status_check": key}, "status"),
            "Conflict",
        )
        self.assertEqual(frappe.db.get_value(CHECK, key, "reported_amount"), "100.01")
        self.assertEqual(
            counts, [frappe.db.count(t) for t in ("Weft Verified Receipt", "Payment Entry")]
        )

    def test_timeout_and_scope(self):
        with (
            patch("weft_mpesa.status_checks.isolated", return_value=True),
            self.assertRaises(frappe.ValidationError),
        ):
            verify_transaction(self.bill.name, "TEST0001")
        with self.assertRaises(frappe.ValidationError):
            verify_transaction(self.bill.name, "TEST0001", "1.001")
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            verify_transaction(self.bill.name, "TEST0001")
        self.provider.assert_not_called()
        frappe.set_user(self.manager.name)
        key = verify_transaction(self.bill.name, "TEST0001")
        timeout = self.provider.call_args.args[-1]
        self.assertEqual(self.deliver(timeout, sample(), callbacks.status_timeout), 200)
        self.assertEqual(frappe.db.get_value(CHECK, key, "status"), "Timed out")
