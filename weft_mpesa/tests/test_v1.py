"""Native request balances, authorized portfolio and public capability boundaries."""

import unittest
from dataclasses import replace
from decimal import Decimal
from unittest.mock import patch

import frappe

from weft_mpesa import operations, payment_links, posting, reporting
from weft_mpesa.daraja.evidence import Receipt
from weft_mpesa.payment_scope import remaining
from weft_mpesa.receipt_records import append_record
from weft_mpesa.receipts import verify_and_store

from .fixtures import company, mode, paybill, sales_document, settings


class TestV1(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.owner = company("V1")
        self.settings = settings(self.owner, approval_policy="Single approver")
        self.bill = paybill(self.owner, mode(self.owner))
        self.customer, self.invoice = sales_document(self.owner)
        self.invoice.submit()

    def request(self):
        return (
            frappe.get_doc(
                doctype="Payment Request",
                company=self.owner.name,
                payment_request_type="Inward",
                party_type="Customer",
                party=self.customer.name,
                currency="KES",
                party_account_currency="KES",
                grand_total=300,
                mute_email=1,
                reference_doctype="Sales Invoice",
                reference_name=self.invoice.name,
            )
            .insert()
            .submit()
        )

    def test_request_balance(self):
        req = self.request()
        alias = frappe.get_doc(
            doctype="Weft Payment Reference",
            company=self.owner.name,
            invoice=self.invoice.name,
            customer=self.customer.name,
        ).insert()
        for n in range(2):
            claim = Receipt(
                "sandbox",
                f"DEPOSIT{n}",
                self.bill.shortcode,
                Decimal("150"),
                alias.payment_reference,
            )
            receipt = verify_and_store(claim, lookup=lambda *_, c=claim: replace(c)).receipt
            append_record(
                "Weft STK Request",
                frappe.generate_hash(length=20),
                company=self.owner.name,
                invoice=self.invoice.name,
                payment_request=req.name,
                status="Verified",
                amount_kes="150",
                receipt_key=receipt,
                account=self.bill.name,
                transaction_id=claim.transaction,
                reference=alias.payment_reference,
            )
            self.assertEqual(remaining(self.invoice, request=req), 150 - n * 150)
            posting.process(receipt)
            posting.process(receipt)
            self.assertEqual(self.invoice.reload().outstanding_amount, 350 - n * 150)
            self.assertEqual(req.reload().outstanding_amount, 150 - n * 150)
        self.assertEqual(req.status, "Paid")
        self.assertEqual(remaining(self.invoice), 200)
        self.assertEqual(payment_links._balance(self.invoice, req, self.settings), 0)
        self.settings.continue_payment = 1
        self.assertEqual(payment_links._balance(self.invoice, req, self.settings), 200)
        records = reporting.data(1, dict(company=self.owner.name))
        self.assertEqual(len(records), 2)

    def test_portfolio_and_permission(self):
        self.assertEqual(operations.portfolio(self.owner.name)[0].name, self.bill.name)
        for index in range(5):
            self.assertEqual(reporting.data(index, dict(company=self.owner.name)), [])
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            reporting.data(0, dict(company=self.owner.name))

    def test_revoked_link(self):
        req = self.request()
        with (
            patch.object(payment_links, "get_url", return_value="https://example.org"),
            patch.object(payment_links.stk_service, "available", return_value=True),
        ):
            token = payment_links.manage(req.name, "replace", self.bill.name).split("#")[1]
            self.assertEqual(payment_links._context(token)[2].name, req.name)
            payment_links.manage(req.name, "revoke")
            with self.assertRaises(frappe.PermissionError):
                payment_links._context(token)

    def test_production_grants_are_distinct(self):
        from weft_mpesa.environment import provisioned

        bill = frappe._dict(
            name="example", company=self.owner.name, environment="Production", shortcode="123456"
        )
        grant = dict(company=bill.company, shortcode=bill.shortcode, collections=True)
        self.assertFalse(provisioned(bill))
        with patch.dict(
            frappe.conf,
            weft_production_site=frappe.local.site,
            weft_production_accounts={bill.name: grant},
            pause_scheduler=0,
        ):
            self.assertTrue(provisioned(bill))
            self.assertFalse(provisioned(bill, "refunds"))
            self.assertFalse(provisioned(self.bill))
            grant.update(refunds=True)
            self.assertTrue(provisioned(bill, "refunds"))
            grant.update(shortcode="123457")
            self.assertFalse(provisioned(bill, "refunds"))

    def test_mail_is_scoped_and_queued_once(self):
        from weft_mpesa import report_mail

        from .fixtures import operator

        user = operator("reports", scope=self.owner)
        schedule = frappe.get_doc(
            doctype=report_mail.SCHEDULE,
            company=self.owner.name,
            report=reporting.REPORTS[0],
            recipient=user.name,
            frequency="Daily",
            attachment="CSV",
            enabled=1,
        ).insert()
        with patch.object(frappe, "sendmail") as send:
            report_mail.deliver(schedule.name)
            report_mail.deliver(schedule.name)
            send.assert_called_once()
            self.assertEqual(send.call_args.kwargs["recipients"], [user.email])
            self.assertTrue(send.call_args.kwargs["attachments"][0]["fcontent"])
            self.assertEqual(frappe.session.user, "Administrator")

    def test_bulk_change_is_bound_to_preview(self):
        args = dict(name=self.bill.name, action="change", field="max_kes", value="95000")
        preview = operations.preview(**args)
        with self.assertRaises(frappe.ValidationError):
            operations.apply_action(**{**args, "value": "96000"}, version=preview["version"])
        operations.apply_action(**args, version=preview["version"])
        self.assertEqual(str(self.bill.reload().max_kes), "95000")
        with self.assertRaises(frappe.ValidationError):
            operations.apply_action(**args, version=preview["version"])

    def test_cross_environment_receipt_cannot_reach_lookup(self):
        claim = Receipt("sandbox", "EXAMPLE1", self.bill.shortcode, Decimal("100"), "Example")
        with patch.dict(frappe.conf, weft_production_site=frappe.local.site):
            with self.assertRaises(frappe.PermissionError):
                verify_and_store(claim, lookup=lambda *_: self.fail("Unexpected provider call"))

    def test_replacement_and_expiry(self):
        from datetime import timedelta

        from frappe.utils import now_datetime

        req = self.request()
        with (
            patch.object(payment_links, "get_url", return_value="https://example.org"),
            patch.object(payment_links.stk_service, "available", return_value=True),
        ):
            old = payment_links.manage(req.name, "replace", self.bill.name).split("#")[1]
            new = payment_links.manage(req.name, "replace", self.bill.name, 1).split("#")[1]
            self.assertNotEqual(old, new)
            with self.assertRaises(frappe.PermissionError):
                payment_links._context(old)
            self.assertEqual(payment_links.manage(req.name, "copy").split("#")[1], new)
            with patch.object(
                payment_links, "now_datetime", return_value=now_datetime() + timedelta(days=2)
            ):
                with self.assertRaises(frappe.PermissionError):
                    payment_links._context(new)

    def test_link_replay_requires_same_payment(self):
        req = self.request()
        with (
            patch.object(payment_links, "get_url", return_value="https://example.org"),
            patch.object(payment_links.stk_service, "available", return_value=True),
        ):
            token = payment_links.manage(req.name, "replace", self.bill.name).split("#")[1]
        name = token.split(".")[0]
        attempt = "a" * 36
        phone = "254700000001"
        append_record(
            "Weft STK Request",
            frappe.generate_hash(length=20),
            company=self.owner.name,
            invoice=self.invoice.name,
            account=self.bill.name,
            payment_link=name,
            payment_request=req.name,
            status="Pending",
            amount_kes="100",
            reference="TEST",
            request_token=payment_links.digest("link", name, attempt),
            intent_hash=payment_links.digest(name, attempt, phone, 100),
        )
        frappe.set_user("Guest")
        with patch.object(payment_links.stk_service, "initiate") as send:
            self.assertTrue(payment_links._prompt(token, phone, 100, attempt))
            for number, value in [(phone, 101), ("254700000002", 100)]:
                with self.assertRaises(frappe.TimestampMismatchError):
                    payment_links._prompt(token, number, value, attempt)
            send.assert_not_called()

    def test_schedule_dispatch_pages_and_isolation(self):
        from weft_mpesa import report_mail

        batch = [frappe._dict(name=f"schedule-{i:03}") for i in range(501)]
        with (
            patch.object(report_mail, "isolated", return_value=False) as isolated,
            patch.object(frappe, "get_all", side_effect=[batch[:500], batch[500:]]) as query,
            patch.object(frappe, "enqueue") as queue,
        ):
            report_mail.dispatch()
            self.assertEqual(query.call_args.kwargs["filters"]["name"], [">", "schedule-499"])
            self.assertEqual(queue.call_count, 501)
            isolated.return_value = True
            report_mail.dispatch()
            self.assertEqual(queue.call_count, 501)

    def test_analytics_reads_each_source_once(self):
        from datetime import datetime

        day = str(datetime.now(reporting.EAT).date())
        counts = []
        for size in (1, 50):
            for n in range(size):
                append_record(
                    "Weft STK Request",
                    frappe.generate_hash(length=20),
                    company=self.owner.name,
                    invoice=self.invoice.name,
                    account=self.bill.name,
                    status="Failed",
                    amount_kes="100",
                    reference=f"TEST{size}{n}",
                )
            reporting.analytics(self.owner.name, day, day)
            with (
                patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql,
                patch.object(reporting, "accounts", wraps=reporting.accounts) as scope,
                patch.object(reporting, "receipts", wraps=reporting.receipts) as receipts,
            ):
                result = reporting.analytics(self.owner.name, day, day)
                counts.append(sql.call_count)
            self.assertEqual(result["attempts"], 1 if size == 1 else 51)
            scope.assert_called_once()
            receipts.assert_called_once()
        self.assertLessEqual(counts[1], counts[0])

    def test_bulk_enrollment_binds_number(self):
        args = dict(name=self.bill.name, action="enroll", number="254700000001")
        with (
            patch.object(operations.sync, "_blocked", return_value=""),
            patch.object(
                operations.setup,
                "destinations",
                return_value={"confirmation": "https://example.org/receive"},
            ),
            patch.object(operations.sync, "register_pull") as register,
        ):
            preview = operations.preview(**args)
            self.assertFalse(preview["blocked"])
            self.assertNotIn(args["number"], str(preview))
            with self.assertRaises(frappe.ValidationError):
                operations.apply_action(
                    **{**args, "number": "254711110001"}, version=preview["version"]
                )
            register.assert_not_called()
            operations.apply_action(**args, version=preview["version"])
            register.assert_called_once()
