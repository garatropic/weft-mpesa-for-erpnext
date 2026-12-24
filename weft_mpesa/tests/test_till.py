import unittest
from decimal import Decimal
from unittest.mock import patch

import frappe

from weft_mpesa import invoice_prompt, stk_service
from weft_mpesa.callback_store import retain
from weft_mpesa.configuration import BILL
from weft_mpesa.daraja.callbacks import Notice
from weft_mpesa.daraja.express import Prompt
from weft_mpesa.policies.reconciliation import HEADER
from weft_mpesa.reconciliation import RUN, import_statement
from weft_mpesa.routing import credentials_for, preview

from .fixtures import company, mode, paybill, sales_documents, settings


class TestTill(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("weft_mpesa.activation.active", return_value=True))
        self.addCleanup(frappe.db.rollback)
        self.owner = company("TL")
        settings(self.owner, paused=0, payer_phone="Authorized override")
        self.till = paybill(
            self.owner,
            mode(self.owner),
            account_type="Till",
            stk_shortcode="555555",
            passkey="sample",
            consumer_key="sample",
            consumer_secret="sample",
            callback_base_url="https://erp.example.org",
        )

    def test_till_scope(self):
        self.assertEqual(credentials_for(self.till.name).business_code, "555555")
        self.assertEqual(preview(self.till.name, "", Decimal(1)).action, "Review")
        self.assertEqual(preview(self.till.name, "", Decimal(999999)).action, "Reject")
        csv = HEADER + "\n123460,TILLTEST1,2026-01-02,Payment,100,"
        for expected in (1, 0):
            run = frappe.get_doc(RUN, import_statement(self.till.name, csv))
            self.assertEqual(run.discovered, expected)
            self.assertEqual(run.get("items")[0].outcome, "Match Till payment")
        self.till.account_type = "Paybill"
        self.till.stk_shortcode = None
        with self.assertRaises(frappe.ValidationError):
            self.till.save()
        self.assertEqual(frappe.db.get_value(BILL, self.till.name, "account_type"), "Till")

    @patch("weft_mpesa.stk_service.isolated", return_value=False)
    @patch(
        "weft_mpesa.stk_service.destinations",
        return_value={"stk": "https://erp.example.org/stk"},
    )
    @patch("weft_mpesa.stk_service.request_prompt", return_value=Prompt("Pending", "CHK1", "MID1"))
    def test_invoice(self, provider, *_):
        _, invoice, _order = sales_documents(self.owner)
        invoice.submit()
        args = (invoice.name, self.till.name, "0700000000", 1)
        with patch.object(frappe.db, "commit"):
            key = invoice_prompt.send(*args)
            with self.assertRaises(frappe.ValidationError):
                invoice_prompt.send(*args)
        self.assertEqual(provider.call_count, 1)
        self.assertEqual(provider.call_args.args[0].account_type, "Till")
        retain(self.till, Notice("TEST01", Decimal(1), checkout="CHK1", merchant="OTHER"))
        self.assertEqual(frappe.db.get_value(stk_service.REQUEST, key, "status"), "Pending")
        retain(self.till, Notice("TEST01", Decimal(1), checkout="CHK1", merchant="MID1"))
        self.assertEqual(frappe.db.get_value(stk_service.REQUEST, key, "status"), "Reported")
        self.assertFalse(frappe.db.count("Weft Verified Receipt"))

    @patch("weft_mpesa.stk_service.isolated", return_value=False)
    @patch(
        "weft_mpesa.stk_service.destinations",
        return_value={"stk": "https://erp.example.org/stk"},
    )
    def test_early_callback(self, *_):
        _, invoice, _order = sales_documents(self.owner)
        invoice.submit()

        def provider(*args):
            retain(self.till, Notice("TEST02", Decimal(1), checkout="EARLY", merchant="M2"))
            return Prompt("Pending", "EARLY", "M2")

        with (
            patch.object(frappe.db, "commit"),
            patch.object(stk_service, "request_prompt", side_effect=provider),
        ):
            key = invoice_prompt.send(invoice.name, self.till.name, "0700000000", 1)
        self.assertEqual(frappe.db.get_value(stk_service.REQUEST, key, "transaction_id"), "TEST02")

    @patch("weft_mpesa.stk_recovery.isolated", return_value=False)
    @patch("weft_mpesa.stk_service.isolated", return_value=False)
    @patch(
        "weft_mpesa.stk_service.destinations",
        return_value={"stk": "https://erp.example.org/stk"},
    )
    @patch("weft_mpesa.stk_service.request_prompt", return_value=Prompt("Pending", "ID1", "MID1"))
    def test_recovery(self, send, *_):
        from frappe.utils import add_to_date, now_datetime

        from weft_mpesa import stk_recovery

        _, invoice, _ = sales_documents(self.owner)
        invoice.submit()
        with (
            patch.object(frappe.db, "commit"),
            patch.object(stk_recovery, "check", return_value="pending") as query,
        ):
            key = invoice_prompt.send(invoice.name, self.till.name, "0700000000", 10)

            def advance():
                past = add_to_date(now_datetime(), minutes=-30)
                frappe.db.set_value(
                    stk_service.REQUEST, key, dict(next_check=past, last_check=past)
                )

            for _ in range(3):
                advance()
                stk_recovery.poll(key)
            self.assertEqual(query.call_count, 3)
            self.assertEqual(
                frappe.db.get_value(stk_service.REQUEST, key, "status"), "Needs reconciliation"
            )
            stk_recovery.poll(key)
            self.assertEqual(query.call_count, 3)
            # A final reservation can outlive a worker crash. A later sweep must
            # recover it without repeating the query or initiating a payment.
            advance()
            frappe.db.set_value(stk_service.REQUEST, key, "status", "Pending")
            self.assertEqual(stk_recovery.poll(key), "Needs reconciliation")
            self.assertFalse(frappe.db.get_value(stk_service.REQUEST, key, "next_check"))
            self.assertEqual(query.call_count, 3)
            advance()

            def late(*args, **kwargs):
                retain(self.till, Notice("TEST09", Decimal(10), checkout="ID1", merchant="MID1"))
                return "pending"

            query.side_effect = late
            self.assertEqual(stk_recovery.check_status(key), "Reported")
            self.assertEqual(send.call_count, 1)
            self.assertFalse(frappe.db.count("Weft Verified Receipt"))
            self.assertFalse(frappe.db.get_value(stk_service.REQUEST, key, "next_check"))

    @patch("weft_mpesa.stk_recovery.isolated", return_value=False)
    @patch("weft_mpesa.stk_service.isolated", return_value=False)
    @patch(
        "weft_mpesa.stk_service.destinations",
        return_value={"stk": "https://erp.example.org/stk"},
    )
    def test_cancellation_then_uncertain_prompt(self, *_):
        from weft_mpesa import stk_recovery

        _, invoice, _ = sales_documents(self.owner)
        invoice.submit()
        args = (invoice.name, self.till.name, "0700000000", 10)
        with (
            patch.object(frappe.db, "commit"),
            patch.object(
                stk_service,
                "request_prompt",
                side_effect=[Prompt("Pending", "C1", "M1"), Prompt("Unconfirmed")],
            ) as send,
            patch.object(stk_recovery, "check", return_value="reported_failure") as query,
        ):
            first = invoice_prompt.send(*args)
            retain(self.till, Notice(checkout="C1", merchant="M1", code="1032"))
            self.assertEqual(
                frappe.db.get_value(stk_service.REQUEST, first, "status"),
                "Reported cancellation",
            )
            with self.assertRaises(frappe.ValidationError):
                invoice_prompt.send(*args)
            frappe.db.set_value(stk_service.REQUEST, first, "business_code", "123456")
            self.assertEqual(stk_recovery.check_status(first), "Needs reconciliation")
            query.assert_not_called()
            frappe.db.set_value(
                stk_service.REQUEST, first, "business_code", self.till.stk_shortcode
            )
            self.assertEqual(stk_recovery.check_status(first), "Failed")
            second = invoice_prompt.send(*args)
            self.assertEqual(stk_recovery.check_status(second), "Unconfirmed")
            with self.assertRaises(frappe.ValidationError):
                invoice_prompt.send(*args)
            self.assertEqual((send.call_count, query.call_count), (2, 1))
            self.assertFalse(frappe.db.count("Weft Verified Receipt"))
