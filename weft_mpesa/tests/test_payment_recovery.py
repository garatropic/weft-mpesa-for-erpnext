"""Synthetic races and persisted outcomes. Never contact a provider."""

import unittest
from decimal import Decimal
from unittest.mock import patch

import frappe

from weft_mpesa import evidence_match, posting, recovery
from weft_mpesa.callback_store import retain
from weft_mpesa.daraja.callbacks import Notice
from weft_mpesa.payment_replay import REPLAY, identity, once
from weft_mpesa.transactions import Payment, record

from .fixtures import company, mode, operator, paybill, sales_documents, settings


class TestPaymentRecovery(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        owner = company("JR")
        self.settings = settings(owner)
        self.bill = paybill(owner, mode(owner))
        _, self.sale, _ = sales_documents(owner)
        self.sale.submit()
        self.alias = frappe.get_doc(
            doctype="Weft Payment Reference",
            company=owner.name,
            invoice=self.sale.name,
            customer=self.sale.customer,
        ).insert()
        self.payment = Payment(
            owner.name,
            self.bill.name,
            "Sandbox",
            self.bill.shortcode,
            "DEMO12345",
            "500.00",
            self.alias.payment_reference,
            "Pull",
        )

    def receive(self):
        p = self.payment
        retain(self.bill, Notice(p.code, Decimal(p.amount), p.reference, p.shortcode))
        evidence_match.observe(p)
        return frappe.db.get_value("Weft M-Pesa Transaction", p.name, "receipt")

    def test_pull_before_notice(self):
        p = self.payment
        evidence_match.observe(p)
        record(p)
        self.assertFalse(frappe.db.get_value("Weft M-Pesa Transaction", p.name, "receipt"))
        retain(self.bill, Notice(p.code, Decimal(p.amount), p.reference, p.shortcode))
        evidence_match.match(p.name)
        key = frappe.db.get_value("Weft M-Pesa Transaction", p.name, "receipt")
        self.assertTrue(key)
        for _ in range(2):
            recovery.attempt_post(key)
        self.assertEqual(self.sale.reload().outstanding_amount, 0)
        self.assertEqual(frappe.db.count("Payment Entry", dict(reference_no=p.code)), 1)

    def test_transient_recovery(self):
        key = self.receive()
        with patch.object(posting.posting_entry, "submit", side_effect=TimeoutError):
            recovery.attempt_post(key)
        pending = frappe.get_doc("Weft Posting", key)
        self.assertEqual(pending.status, "Retry scheduled")
        self.assertTrue(pending.retry_at)
        recovery.attempt_post(key)
        self.assertEqual(pending.reload().status, "Posted")
        self.assertEqual(pending.attempts, 2)

    def test_replayed_key(self):
        key = "synthetic-retry"
        owner = self.sale.company
        self.assertEqual(once(key, ["A"], lambda: "first", company=owner), "first")

        def unexpected():
            self.fail("A retry must not repeat the operation")

        self.assertEqual(once(key, ["A"], unexpected, company=owner), "first")
        with self.assertRaises(frappe.TimestampMismatchError):
            once(key, ["B"], unexpected, company=owner)
        with self.assertRaises(frappe.PermissionError):
            once(key, ["A"], unexpected, company=company("RX").name)
        frappe.db.set_value(REPLAY, identity(key), "company", "")
        with self.assertRaises(frappe.TimestampMismatchError):
            once(key, ["A"], unexpected, company=owner)

    def test_saved_results_are_internal(self):
        self.addCleanup(frappe.set_user, frappe.session.user)
        owner = frappe.get_doc("Company", self.sale.company)
        local = operator("localreplay", scope=owner)
        other = operator("otherreplay", scope=company("RO"))
        key = "internal-result"
        once(key, ["A"], lambda: {"status": "Matched"}, company=owner.name)
        name = identity(key)
        self.assertEqual(frappe.db.get_value(REPLAY, name, "company"), owner.name)
        for manager in (local, other):
            frappe.set_user(manager.name)
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc(REPLAY, name).check_permission("read")
            self.assertFalse(frappe.has_permission(REPLAY, "read"))
            try:
                results = frappe.get_list(REPLAY, fields=["name", "result"])
            except frappe.PermissionError:
                continue
            self.assertEqual(results, [])

    def test_independent_lookup_and_replay(self):
        from weft_mpesa.receipt_records import append_record

        p = self.payment
        append_record(
            "Weft STK Request",
            "LOOKUP01",
            company=p.company,
            account=p.paybill,
            invoice=self.sale.name,
            status="Reported",
            check_result="reported_success",
            reference=p.reference,
            amount_kes=p.amount,
            merchant="TEST-M",
            checkout="TEST-C",
        )
        record(p)
        self.assertFalse(frappe.db.get_value("Weft M-Pesa Transaction", p.name, "receipt"))
        evidence_match.observe(p)
        req = frappe.get_doc("Weft STK Request", "LOOKUP01")
        self.assertTrue(req.receipt_key)
        recovery.attempt_post(req.receipt_key)
        retain(self.bill, Notice(p.code, Decimal(p.amount), checkout="TEST-C", merchant="TEST-M"))
        self.assertEqual(req.reload().status, "Paid")
        self.assertEqual(frappe.db.count("Payment Entry", dict(reference_no=p.code)), 1)

    def test_company_approval_inheritance(self):
        from weft_mpesa import posting_workflow
        from weft_mpesa.api.v1 import approvals
        from weft_mpesa.controls import ACCESS

        frappe.db.set_value(self.settings.doctype, self.settings.name, "posting", "Review first")
        key = self.receive()
        recovery.attempt_post(key)
        self.assertEqual(posting.actions(key), ["Request approval"])
        grant = frappe.get_doc(
            dict(
                doctype=ACCESS,
                company=self.bill.company,
                account=self.bill.name,
                actor=frappe.session.user,
                identity_type="Integration",
                can_view=1,
            )
        ).insert()
        initial = approvals.get(posting_workflow.POSTING, key)
        state = approvals.submit(
            posting_workflow.POSTING,
            key,
            "Request approval",
            initial["revision"],
            "test-submit-approval",
        )
        self.assertEqual(state["actions"], [])
        with self.assertRaises(frappe.PermissionError):
            approvals.transition(
                posting_workflow.POSTING, key, "Approve", state["revision"], "test-deny-approval"
            )
        self.assertTrue(grant.name)
        self.assertEqual(self.sale.reload().outstanding_amount, 500)
