import unittest
from dataclasses import replace
from decimal import Decimal
from unittest.mock import patch

import frappe

from weft_mpesa import posting, posting_workflow
from weft_mpesa.daraja.evidence import Receipt
from weft_mpesa.posting_workflow import POSTING
from weft_mpesa.receipts import RECEIPT, verify_and_store

from .fixtures import company, ledger, mode, operator, paybill, sales_documents, settings


class TestPosting(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.owner = company("PE")
        self.settings = settings(self.owner, approval_policy="Single approver")
        self.bill = paybill(self.owner, mode(self.owner))
        self.customer, self.invoice, _order = sales_documents(self.owner)
        self.invoice.submit()
        self.alias = frappe.get_doc(
            doctype="Weft Payment Reference",
            company=self.owner.name,
            invoice=self.invoice.name,
            customer=self.customer.name,
        ).insert()

    def receive(self, amount="500", code="PAY1", reference=None):
        claim = Receipt(
            "sandbox",
            code,
            self.bill.shortcode,
            Decimal(amount),
            reference or self.alias.payment_reference,
        )
        return verify_and_store(claim, lookup=lambda *_: replace(claim)).receipt

    def test_partial_and_excess(self):
        for code, amount, balance, credit in [("PAY1", "150", 350, 0), ("PAY2", "400", 0, 50)]:
            key = self.receive(amount, code)
            posting.process(key)
            posting.process(key)
            entry = frappe.get_doc("Payment Entry", frappe.db.get_value(POSTING, key, "entry"))
            self.assertEqual((entry.docstatus, entry.unallocated_amount), (1, credit))
            doc = frappe.get_doc(POSTING, key)
            self.assertEqual(doc.delivery_state, "SMS · Disabled")
            self.assertFalse(doc.delivery_due)
            self.assertEqual(self.invoice.reload().outstanding_amount, balance)
            self.assertEqual(frappe.db.count("Payment Entry", dict(reference_no=code)), 1)
            accounts = set(
                frappe.get_all("GL Entry", filters=dict(voucher_no=entry.name), pluck="account")
            )
            self.assertEqual(accounts, {self.bill.collection_account, self.invoice.debit_to})

    def test_recovery(self):
        key = self.receive()
        frappe.db.savepoint("before_post")
        with (
            patch(
                "erpnext.accounts.doctype.payment_entry.payment_entry.PaymentEntry.on_submit",
                side_effect=RuntimeError,
            ),
            self.assertRaises(RuntimeError),
        ):
            posting.process(key)
        frappe.db.rollback(save_point="before_post")
        self.assertTrue(frappe.db.exists(RECEIPT, key))
        self.assertFalse(frappe.db.exists("Payment Entry", dict(reference_no="PAY1")))
        posting.process(key)
        self.assertEqual(self.invoice.reload().outstanding_amount, 0)
        later = self.receive(code="LATE")
        posting.process(later)
        self.assertEqual(frappe.db.get_value(POSTING, later, "status"), "Needs review")

    def test_review(self):
        frappe.db.set_value(self.settings.doctype, self.settings.name, "posting", "Review first")
        key = self.receive()
        posting.process(key)
        self.assertEqual(self.invoice.reload().outstanding_amount, 500)
        self.assertIn("Approve", posting.actions(key))
        posting.decide(key, "Approve", str(frappe.db.get_value(POSTING, key, "modified")))
        self.assertEqual(self.invoice.reload().outstanding_amount, 0)

    def test_independent(self):
        frappe.db.set_value(self.settings.doctype, self.settings.name, "posting", "Review first")
        posting_workflow.preview(self.settings.name, 1)
        self.assertFalse(self.settings.reload().posting_template)
        posting_workflow.adopt(self.settings.name, 1)
        # Some versions add a mapping automatically on company creation.
        other = company("PM")
        payment_mode = frappe.get_doc("Mode of Payment", self.bill.mode_of_payment)
        if not any(row.company == other.name for row in payment_mode.accounts):
            payment_mode.append("accounts", dict(company=other.name, default_account=ledger(other)))
            payment_mode.save()
        checker = operator("checker", scope=self.owner)
        key = self.receive()
        posting.process(key)
        posting.decide(key, "Request approval", str(frappe.db.get_value(POSTING, key, "modified")))
        modified = str(frappe.db.get_value(POSTING, key, "modified"))
        with self.assertRaises(frappe.PermissionError):
            posting.decide(key, "Approve", modified)
        frappe.set_user(checker.name)
        posting.decide(key, "Approve", modified)
        self.assertEqual(self.invoice.reload().outstanding_amount, 0)

    def test_customer_credit_and_fifo(self):
        ref = frappe.get_doc(
            doctype="Weft Payment Reference", company=self.owner.name, customer=self.customer.name
        ).insert()
        for method, code, credit in [("Credit", "CREDIT1", 100), ("FIFO", "FIFO1", 0)]:
            frappe.db.set_value(
                self.settings.doctype, self.settings.name, "customer_accounts", method
            )
            key = self.receive("100", code, ref.payment_reference)
            posting.process(key)
            entry = frappe.get_doc("Payment Entry", frappe.db.get_value(POSTING, key, "entry"))
            self.assertEqual(entry.unallocated_amount, credit)
        self.assertEqual(self.invoice.reload().outstanding_amount, 400)

    def test_changed_balance_requires_new_decision(self):
        frappe.db.set_value(self.settings.doctype, self.settings.name, "posting", "Review first")
        first = self.receive()
        second = self.receive("100", "SECOND")
        for key in [first, second]:
            posting.process(key)
        for key in [second, first]:
            posting.decide(key, "Approve", str(frappe.db.get_value(POSTING, key, "modified")))
        doc = frappe.get_doc(POSTING, first)
        self.assertEqual((doc.status, doc.credit), ("Awaiting approval", "100.00"))
        self.assertEqual(self.invoice.reload().outstanding_amount, 400)

    def test_scoped_versioned_approval(self):
        frappe.db.set_value(self.settings.doctype, self.settings.name, "posting", "Review first")
        workflow = posting_workflow.adopt(self.settings.name)
        outsider = operator("foreign", scope=company("XX"))
        key = self.receive()
        posting.process(key)
        template = frappe.get_doc("Workflow", workflow)
        template.transitions[0].allowed = "System Manager"
        template.save()
        manager = operator("localreview", scope=self.owner)
        frappe.set_user(outsider.name)
        with self.assertRaises(frappe.PermissionError):
            posting.actions(key)
        frappe.set_user(manager.name)
        self.assertIn("Approve", posting.actions(key))
        doc = frappe.get_doc(POSTING, key)
        doc.status = "Posted"
        with self.assertRaises(frappe.PermissionError):
            doc.save(ignore_permissions=True)

    def test_hold_removes_stale_approval(self):
        frappe.db.set_value(self.settings.doctype, self.settings.name, "posting", "Review first")
        key = self.receive()
        posting.process(key)
        row = frappe.get_doc(POSTING, key)
        self.assertEqual(row.invoice, self.invoice.name)
        self.invoice.cancel()
        posting.decide(key, "Approve", str(row.modified))
        row.reload()
        self.assertEqual(row.status, "Needs review")
        self.assertFalse(
            any([row.invoice, row.allocated, row.credit, row.entry, row.workflow_state])
        )
        self.assertFalse(posting.actions(key))

    def test_active_workflow_is_not_bypassed(self):
        template = posting_workflow.adopt(self.settings.name, 1)
        custom = frappe.copy_doc(frappe.get_doc("Workflow", template))
        custom.workflow_name = "Custom approval"
        custom.is_active = 1
        custom.insert()
        self.addCleanup(frappe.clear_cache, doctype=POSTING)
        key = self.receive()
        posting.process(key)
        row = frappe.get_doc(POSTING, key)
        self.assertEqual(row.status, "Needs review")
        self.assertFalse(row.entry)
        self.assertEqual(self.invoice.reload().outstanding_amount, 500)

    def test_company_workflow_cannot_shorten_review(self):
        workflow = posting_workflow
        self.assertFalse(workflow._required_stages(workflow.preview(self.settings.name), 2))
        steps = workflow.preview(self.settings.name, 1)
        self.assertTrue(workflow._required_stages(steps, 2))
        # A third stage existing on only one path does not enforce multi-stage review.
        steps.extend(
            [
                dict(state=workflow.CHECK, next_state="Second review"),
                dict(state="Second review", next_state=workflow.DONE),
            ]
        )
        self.assertFalse(workflow._required_stages(steps, 3))

    def test_template_validation(self):
        steps = posting_workflow.preview(self.settings.name, 1)
        self.assertTrue(posting_workflow._valid_steps(steps))
        self.assertFalse(posting_workflow._valid_steps(steps[:1]))
        self.assertFalse(
            posting_workflow._valid_steps(
                steps + [dict(steps[1], next_state=posting_workflow.DENIED)]
            )
        )

    def test_multiple_fifo_candidates_keep_full_credit(self):
        frappe.db.set_value(self.settings.doctype, self.settings.name, "customer_accounts", "FIFO")
        second = frappe.copy_doc(self.invoice)
        second.insert()
        second.reload().submit()
        alias = frappe.get_doc(
            doctype="Weft Payment Reference", company=self.owner.name, customer=self.customer.name
        ).insert()
        key = self.receive("25.10", "MULTIPLE", alias.payment_reference)
        posting.process(key)
        doc = frappe.get_doc(POSTING, key)
        self.assertEqual(doc.detail, ", ".join(sorted([self.invoice.name, second.name])))
        self.assertFalse(doc.invoice)
        self.assertEqual(
            frappe.db.get_value("Payment Entry", doc.entry, "unallocated_amount"), 25.10
        )
        self.assertEqual(
            (self.invoice.reload().outstanding_amount, second.reload().outstanding_amount),
            (500, 500),
        )

    def test_notification_replay_and_uncertain_outcome(self):

        from frappe.utils import now_datetime

        from weft_mpesa import confirmations

        frappe.db.set_value(self.settings.doctype, self.settings.name, "notifications_sms", "On")
        key = self.receive("150")
        posting.process(key)
        sent = []

        def adapter(**kwargs):
            sent.append(kwargs)
            if len(sent) == 1:
                raise TimeoutError
            return "Delivered"

        hooks = {"weft_approved_contact": lambda **kw: "approved", "weft_confirm_sms": adapter}
        original = frappe.get_hooks
        attr = frappe.get_attr

        def resolve(path):
            return hooks.get(path) or attr(path)

        def paths(hook=None, *args, **kwargs):
            return [hook] if hook in hooks else original(hook, *args, **kwargs)

        with patch.object(frappe, "get_hooks", paths), patch.object(frappe, "get_attr", resolve):
            confirmations.deliver(key)
            posting.process(key)
            frappe.db.set_value(POSTING, key, "delivery_due", now_datetime())
            confirmations.deliver(key)
            confirmations.deliver(key)
        self.assertEqual(len(sent), 2)
        self.assertEqual(sent[0]["recipient"], "approved")
        self.assertIn("350.00", sent[0]["message"])
        self.assertTrue(sent[1]["lookup"])
        self.assertEqual(sent[0]["key"], sent[1]["key"])
        self.assertEqual(frappe.db.get_value(POSTING, key, "delivery_state"), "SMS · Delivered")
        self.assertEqual(self.invoice.reload().outstanding_amount, 350)

    def test_extension_veto_blocks_entry(self):
        key = self.receive()
        with patch("weft_mpesa.extensions.dimensions", return_value=None):
            posting.process(key)
        self.assertEqual(frappe.db.get_value(POSTING, key, "status"), "Needs review")
        self.assertEqual(self.invoice.reload().outstanding_amount, 500)

    def test_rule_cannot_change_amount_or_add_unknown_dimensions(self):
        from weft_mpesa.extensions import dimensions

        for result in ({"paid_amount": 0}, {"company": "Other"}, None, {}):
            with (
                patch.object(frappe, "get_hooks", return_value=["rule"]),
                patch.object(frappe, "get_attr", return_value=lambda value=result, **kwargs: value),
            ):
                self.assertEqual(dimensions("A", "B", "C", None), {} if result == {} else None)

    def test_confirmation_consent_and_failure_retries(self):
        from frappe.utils import now_datetime

        from weft_mpesa import confirmations

        frappe.db.set_value(
            self.settings.doctype,
            self.settings.name,
            dict(notifications_sms="On", notifications_email="On", notifications_whatsapp="On"),
        )
        key = self.receive("150")
        posting.process(key)
        attempts = []

        def send(**kwargs):
            attempts.append(kwargs["key"])
            return "Failed"

        def consent(channel, **kwargs):
            return {"email": None, "sms": False, "whatsapp": "approved"}[channel]

        original = frappe.get_hooks
        attr = frappe.get_attr

        def paths(hook=None, *args, **kwargs):
            if hook in (
                "weft_confirm_sms",
                "weft_confirm_whatsapp",
                "weft_confirm_email",
                "weft_approved_contact",
            ):
                return [hook]
            return original(hook, *args, **kwargs)

        def resolve(path):
            if path == "weft_approved_contact":
                return consent
            if path.startswith("weft_confirm_"):
                return send
            return attr(path)

        with patch.object(frappe, "get_hooks", paths), patch.object(frappe, "get_attr", resolve):
            for _ in range(3):
                frappe.db.set_value(POSTING, key, "delivery_due", now_datetime())
                confirmations.deliver(key)
        self.assertEqual(attempts, [f"{key}:whatsapp:{i}" for i in (1, 2, 3)])
        doc = frappe.get_doc(POSTING, key)
        self.assertIn("Opted out", doc.delivery_state)
        self.assertIn("No approved contact", doc.delivery_state)
        self.assertIn("Retries exhausted", doc.delivery_state)
        self.assertFalse(doc.delivery_due)
        self.assertEqual(self.invoice.reload().outstanding_amount, 350)

    def test_dimension_and_once_only_companion_action(self):
        from weft_mpesa import confirmations

        key = self.receive()
        actions = []
        original = frappe.get_hooks
        attr = frappe.get_attr

        def effect(**kwargs):
            actions.append(kwargs["key"])
            return "Delivered"

        def dimension(**kwargs):
            return {"cost_center": self.owner.cost_center}

        hooks = {"weft_payment_rules": dimension, "weft_after_posting": effect}

        def paths(hook=None, *args, **kwargs):
            return [hook] if hook in hooks else original(hook, *args, **kwargs)

        def resolve(path):
            return hooks.get(path) or attr(path)

        with patch.object(frappe, "get_hooks", paths), patch.object(frappe, "get_attr", resolve):
            posting.process(key)
            self.assertFalse(actions)
            entry = frappe.db.get_value(POSTING, key, "entry")
            self.assertEqual(
                frappe.db.get_value("Payment Entry", entry, "cost_center"), self.owner.cost_center
            )
            confirmations.deliver(key)
            posting.process(key)
            confirmations.deliver(key)
        self.assertEqual(actions, [f"{key}:extension:1"])

    def test_customer_correction_stops_queued_confirmation(self):
        from weft_mpesa import confirmations
        from weft_mpesa.finance import service

        frappe.db.set_value(self.settings.doctype, self.settings.name, "notifications_sms", "On")
        key = self.receive("150")
        posting.process(key)
        doc = frappe.get_doc(POSTING, key)
        self.assertTrue(doc.delivery_due)
        other, _, _ = sales_documents(self.owner, "-CORRECTION")
        service.submit(
            "reallocation",
            "correct-recipient",
            key,
            dict(
                revision=str(frappe.db.get_value("Payment Entry", doc.entry, "modified")),
                correct_customer=other.name,
                reason="Review customer assignment",
            ),
        )
        with patch.object(confirmations, "_send") as gateway:
            confirmations.deliver(key)
            gateway.assert_not_called()
        doc.reload()
        self.assertIn("Customer correction", doc.delivery_state)
        self.assertFalse(doc.delivery_due)
        self.assertEqual(self.invoice.reload().outstanding_amount, 350)
