import json
import unittest
from decimal import Decimal
from unittest.mock import patch

import frappe

from weft_mpesa import activation, activation_tests, posting
from weft_mpesa.api.v1 import accounts, payments, stk
from weft_mpesa.controls import ACCESS
from weft_mpesa.daraja.express import Prompt
from weft_mpesa.order_balance import ORDER, REQUEST, remaining

from .fixtures import company, mode, paybill, sales_documents, settings


class TestOrderCollection(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        self.owner = company("OR")
        self.config = settings(
            self.owner,
            paused=1,
            approval_policy="Single approver",
            payer_phone="Authorized override",
            c2b="Disabled",
        )
        self.bill = paybill(
            self.owner,
            mode(self.owner),
            code="123469",
            passkey="sample",
            consumer_key="sample",
            consumer_secret="sample",
            callback_base_url="https://erp.example.org",
        )
        self.enterContext(patch("weft_mpesa.stk_service.isolated", return_value=False))
        self.enterContext(patch("weft_mpesa.paybill_setup.isolated", return_value=False))
        self.enterContext(patch("weft_mpesa.activation_tests.isolated", return_value=False))
        self.enterContext(patch.object(frappe.db, "commit"))
        self.send = self.enterContext(
            patch(
                "weft_mpesa.stk_service.request_prompt",
                return_value=Prompt("Pending", "ORDCHK", "ORDMID"),
            )
        )

    def test_activation(self):
        bill = self.bill
        version = activation.summary(bill, self.config)["version"]
        with self.assertRaises(frappe.ValidationError):
            activation.approve(bill.name, version, "Approve")
        activation_tests.run(bill.name, version, "simulation")
        with patch(
            "weft_mpesa.activation_tests.validate_credentials", return_value="authenticated"
        ):
            activation_tests.run(bill.name, version, "credentials")
        self.assertEqual(activation.summary(bill.reload(), self.config)["missing"], ["stk"])
        self.assertFalse(frappe.db.count("Payment Entry", dict(company=self.owner.name)))
        bill.passkey = "replacement"
        bill.save()
        with self.assertRaises(frappe.ValidationError):
            activation.approve(bill.name, version, "Approve")
        self.assertFalse(activation.active(bill, self.config))

    def prepare(self):
        _, _, order = sales_documents(self.owner, "-ORDER")
        order.items[0].qty = 5
        order.items[0].rate = 100
        order.items[0].price_list_rate = 100
        order.save()
        order.submit()
        self.order = order.reload()
        self.grant = frappe.get_doc(
            doctype=ACCESS,
            actor=frappe.session.user,
            company=self.owner.name,
            account=self.bill.name,
            can_view=1,
            can_prompt=1,
            can_approve=1,
            identity_type="Individual",
        ).insert()
        self.args = (ORDER, order.name, self.bill.name, "0700000000", 200, "deposit-0001")
        with self.assertRaises(frappe.PermissionError):
            stk.request(*self.args)
        frappe.db.set_value(ACCESS, self.grant.name, "allow_order", 1)
        frappe.db.set_value(self.config.doctype, self.config.name, "paused", 0)
        self.config.reload()
        tests = activation.checks(self.bill, self.config)
        state = activation.state(self.bill)
        state.update(passed=tests, active=activation.version(self.bill, self.config, tests))
        frappe.db.set_value(
            self.bill.doctype, self.bill.name, "activation_state", json.dumps(state)
        )
        self.assertEqual(accounts.list_available(ORDER, order.name)[0]["maximum"], 500)
        request = stk.request(*self.args)
        self.assertEqual(request, stk.request(*self.args))
        self.assertEqual(self.send.call_count, 1)
        self.key = request["request_id"]
        with self.assertRaises(frappe.ValidationError):
            stk.request(*self.args[:-1], "deposit-0002")
        self.assertEqual(order.reload().advance_paid, 0)
        self.receipt = self.verify(self.key, "ORDTEST11")
        self.assertEqual(remaining(order), 300)

    def verify(self, key, code):
        row = frappe.get_doc(REQUEST, key)
        from weft_mpesa import evidence_match
        from weft_mpesa.callback_store import retain
        from weft_mpesa.daraja.callbacks import Notice
        from weft_mpesa.transactions import Payment

        proof = Payment(
            self.owner.name,
            self.bill.name,
            "Sandbox",
            self.bill.shortcode,
            code,
            "200.00",
            row.reference,
            "Pull",
        )
        notice = Notice(
            proof.code, Decimal(proof.amount), checkout=row.checkout, merchant=row.merchant
        )
        retain(self.bill, notice)
        self.assertEqual(stk.status(key)["status"], "Reported")
        self.assertFalse(row.reload().receipt_key)
        evidence_match.observe(proof)
        retain(self.bill, notice)
        self.assertTrue(row.reload().receipt_key)
        return row.receipt_key

    def test_multiple_deposits_after_billing(self):
        from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

        self.prepare()
        self.send.return_value = Prompt("Pending", "OTHERCHK", "OTHERMID")
        second = self.verify(
            stk.request(*self.args[:-1], "deposit-next")["request_id"], "ORDTEST12"
        )
        self.assertEqual(remaining(self.order), 100)
        invoice = make_sales_invoice(self.order.name)
        invoice.items[0].qty = 4
        invoice.insert()
        invoice.submit()
        for receipt, applied in [(second, 0), (self.receipt, 100)]:
            posting.process(receipt)
            post = frappe.get_doc("Weft Posting", receipt)
            self.assertEqual(post.status, "Awaiting approval")
            self.assertEqual(Decimal(post.allocated), applied)
            self.assertEqual(Decimal(post.credit), 200 - applied)
            posting.decide(receipt, "Approve", str(post.modified))
            entry = frappe.get_doc("Payment Entry", post.reload().entry)
            self.assertEqual(entry.unallocated_amount, 200 - applied)
            self.assertEqual(len(entry.references), int(bool(applied)))
        self.assertEqual(self.order.reload().advance_paid, 100)
        self.assertEqual(invoice.reload().outstanding_amount, 400)

    def test_order_reviewers_and_grants(self):
        from weft_mpesa import posting_workflow as wf
        from weft_mpesa.api.v1 import approvals

        from .fixtures import operator

        self.prepare()
        self.addCleanup(frappe.set_user, frappe.session.user)
        reviewers = [operator(name, scope=self.owner) for name in ("ordfirst", "ordfinal")]
        grants = []
        for user in reviewers:
            user.add_roles("Sales User")
            grant = frappe.copy_doc(self.grant.reload())
            grant.actor = user.name
            grants.append(grant.insert())
        steps = wf.preview(self.config.name, 1)
        steps[1]["next_state"] = "Weft Second Review"
        steps.append(
            dict(
                state="Weft Second Review",
                action="Finalize",
                next_state=wf.DONE,
                allowed=wf.ROLE,
                allow_self_approval=0,
            )
        )
        template = wf.create_template("Order review test", wf.POSTING, steps)
        frappe.db.set_value(
            self.config.doctype,
            self.config.name,
            dict(
                advance_posting="Review first",
                advance_approval="Multi-stage",
                posting_template=template.name,
            ),
        )
        posting.process(self.receipt)
        post = frappe.get_doc(wf.POSTING, self.receipt)

        def act(action):
            posting.decide(post.name, action, str(post.reload().modified))

        act("Request approval")
        frappe.db.set_value(ACCESS, grants[0].name, "can_approve", 0)
        frappe.set_user(reviewers[0].name)
        self.assertEqual(posting.actions(post.name), [])
        self.assertEqual(approvals.get(wf.POSTING, post.name)["actions"], [])
        with self.assertRaises(frappe.PermissionError):
            act("Approve")
        frappe.set_user("Administrator")
        frappe.db.set_value(ACCESS, grants[0].name, "can_approve", 1)
        frappe.set_user(reviewers[0].name)
        act("Approve")
        self.assertEqual(posting.actions(post.name), [])
        with self.assertRaises(frappe.PermissionError):
            act("Finalize")
        frappe.set_user(reviewers[1].name)
        self.assertEqual(posting.actions(post.name), ["Finalize"])
        act("Finalize")
        self.assertEqual(post.reload().status, "Posted")

    def test_reverting_settings_requires_new_approval(self):
        from .test_setup import confirm

        self.prepare()
        bill = self.bill.reload()
        for doc in (bill, self.config):
            old = doc.max_kes
            version = activation.summary(bill, self.config)["version"]
            doc.max_kes = "4000"
            confirm(doc)
            self.assertFalse(activation.active(bill, self.config))
            doc.max_kes = old
            confirm(doc)
            summary = activation.summary(bill, self.config)
            self.assertFalse(summary["active"])
            self.assertEqual(summary["missing"], [])
            with self.assertRaises(frappe.ValidationError):
                activation.approve(bill.name, version, "Approve")
            activation.approve(bill.name, summary["version"], "Approve")
            self.assertTrue(activation.active(bill.reload(), self.config))

    def test_failed_simulation_cannot_pass(self):
        version = activation.summary(self.bill, self.config)["version"]
        with patch(
            "weft_mpesa.policies.simulation.split", return_value=(Decimal(0), Decimal(2000))
        ):
            with self.assertRaises(frappe.ValidationError):
                activation_tests.run(self.bill.name, version, "simulation")
        self.assertIn("simulation", activation.summary(self.bill.reload(), self.config)["missing"])

    def test_order_advance(self):
        self.prepare()
        posting.process(self.receipt)
        posting.process(self.receipt)
        self.assertEqual(self.order.reload().advance_paid, 200)
        self.assertEqual(remaining(self.order), 300)
        self.assertEqual(stk.status(self.key)["status"], "Paid")
        self.assertEqual(frappe.db.count("Payment Entry", dict(reference_no="ORDTEST11")), 1)
        args = (ORDER, self.order.name, self.bill.name, self.receipt)
        self.assertTrue(payments.get_receipt(*args).entry)
        original = frappe.has_permission

        def restricted(doctype, *args, **kwargs):
            return doctype != "Payment Entry" and original(doctype, *args, **kwargs)

        with patch.object(frappe, "has_permission", side_effect=restricted):
            self.assertIsNone(payments.get_receipt(*args).entry)

    def test_cancelled(self):
        self.prepare()
        self.order.cancel()
        posting.process(self.receipt)
        self.assertEqual(stk.status(self.key)["posting_status"], "Needs review")
        self.assertFalse(frappe.db.count("Payment Entry", dict(reference_no="ORDTEST11")))

    def test_partial_billing_split(self):
        from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

        from weft_mpesa.api.v1 import approvals

        self.prepare()
        invoice = make_sales_invoice(self.order.name)
        invoice.items[0].qty = 4
        invoice.insert()
        invoice.submit()
        posting.process(self.receipt)
        doc = frappe.get_doc("Weft Posting", self.receipt)
        self.assertEqual(doc.status, "Awaiting approval")
        self.assertEqual((Decimal(doc.allocated), Decimal(doc.credit)), (100, 100))
        approvals.transition(
            doc.doctype, doc.name, "Approve", str(doc.modified), "review-split-001"
        )
        payment = frappe.get_doc("Payment Entry", doc.reload().entry)
        self.assertEqual(payment.unallocated_amount, 100)
        self.assertEqual(self.order.reload().advance_paid, 100)
        self.assertEqual(invoice.reload().outstanding_amount, 400)
        self.assertEqual(remaining(self.order), 0)

    def test_apply_advance_to_invoice(self):
        from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice

        self.prepare()
        posting.process(self.receipt)
        invoice = make_sales_invoice(self.order.name)
        invoice.set_advances()
        invoice.insert()
        invoice.submit()
        self.assertEqual(invoice.reload().outstanding_amount, 300)
        self.assertEqual(frappe.db.count("Payment Entry", dict(reference_no="ORDTEST11")), 1)

    def test_activate_stk(self):
        from weft_mpesa.callback_store import retain
        from weft_mpesa.daraja.callbacks import Notice

        bill = self.bill
        args = (bill.name, activation.summary(bill, self.config)["version"])
        with (
            patch("weft_mpesa.activation_tests.validate_credentials", return_value="authenticated"),
            patch(
                "weft_mpesa.activation_tests.request_prompt",
                return_value=Prompt("Pending", "SIMCHK", "SIMMID"),
            ) as send,
        ):
            for test in ("simulation", "credentials"):
                activation_tests.run(*args, test)
            activation_tests.run(*args, "stk", "0700000000")
            self.assertFalse(activation.active(bill.reload(), self.config))
            retain(bill, Notice("SIM001", Decimal(1), checkout="SIMCHK", merchant="SIMMID"))
            activation_tests.run(*args, "stk")
            self.assertEqual(send.call_count, 1)
            activation.approve(*args, "Approve")
            self.assertTrue(activation.active(bill.reload(), self.config))
            bill.passkey = "new-value"
            bill.save()
            self.assertFalse(activation.active(bill.reload(), self.config))
            self.assertEqual(activation.summary(bill, self.config)["missing"], ["stk"])

    def test_override_uses_old_policy(self):
        from weft_mpesa.settings_review import decide

        from .fixtures import operator
        from .test_setup import confirm

        self.addCleanup(frappe.set_user, frappe.session.user)
        reviewer = operator("orderreview", scope=self.owner)
        self.config.approval_policy = "Maker-checker"
        confirm(self.config)
        self.bill.activation_approval = "Single approver"
        self.bill.activation_reason = "Branch sandbox trial"
        confirm(self.bill)
        self.assertFalse(self.bill.activation_approval)
        args = (self.bill.doctype, self.bill.name, self.bill.revision, "approve")
        with self.assertRaises(frappe.PermissionError):
            decide(*args)
        frappe.set_user(reviewer.name)
        decide(*args)
        self.assertEqual(self.bill.reload().activation_approval, "Single approver")

    def test_reserved_deposit_allows_next_prompt(self):
        self.prepare()
        self.send.return_value = Prompt("Pending", "OTHERCHK", "OTHERMID")
        with self.assertRaises(frappe.ValidationError):
            stk.request(*self.args[:4], 301, "deposit-over")
        stk.request(*self.args[:4], 300, "deposit-rest")
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(len(stk.order_history(self.order.name)), 2)
        frappe.db.set_value(ACCESS, self.grant.name, "allow_order", 0)
        self.assertEqual(stk.order_history(self.order.name), [])
        with self.assertRaises(frappe.PermissionError):
            stk.status(self.key)

    def test_c2b_requires_delivery_and_correct_timeout(self):
        from frappe.utils import add_to_date, now_datetime

        from weft_mpesa.callback_store import receiver, retain, validation_decision
        from weft_mpesa.configuration import effective
        from weft_mpesa.daraja.callbacks import Notice
        from weft_mpesa.paybill_setup import destinations, registration_state

        bill = self.bill
        frappe.db.set_value(
            self.config.doctype, self.config.name, dict(c2b="Enabled", stk="Disabled")
        )
        self.config.reload()
        frappe.db.set_value(bill.doctype, bill.name, "external_validation", 1)
        bill.reload()
        state = registration_state(
            bill, self.config, effective(self.config, bill), destinations(bill)
        )
        frappe.db.set_value(
            bill.doctype,
            bill.name,
            dict(
                registration_target=state["target"],
                registration_status="Accepted",
                registration_time=add_to_date(now_datetime(), minutes=-1),
            ),
        )
        args = (bill.name, activation.summary(bill.reload(), self.config)["version"])
        activation_tests.run(*args, "simulation")
        with patch(
            "weft_mpesa.activation_tests.validate_credentials", return_value="authenticated"
        ):
            activation_tests.run(*args, "credentials")
        activation_tests.run(*args, "c2b", "TESTC2B", "Cancelled")
        self.assertEqual(activation.summary(bill.reload(), self.config)["missing"], ["c2b"])
        retain(bill, Notice("TESTC2B", Decimal(1), "TEST001", bill.shortcode))
        with self.assertRaises(frappe.ValidationError):
            activation_tests.run(*args, "c2b", "TESTC2B", "Completed")
        activation_tests.run(*args, "c2b", "TESTC2B", "Cancelled")
        activation.approve(*args, "Approve")
        frappe.db.set_value(self.config.doctype, self.config.name, "paused", 0)
        notice = Notice("NEXT01", Decimal(1), "UNMATCHED", bill.shortcode)
        self.assertEqual(
            validation_decision(receiver(bill.name, lock=False), notice).rejection, "reference"
        )
        self.assertTrue(frappe.db.exists("Weft Activation Check", dict(account=bill.name)))
        self.assertFalse(frappe.db.exists("Payment Entry", dict(company=self.owner.name)))

    def test_history_query_budget(self):
        from weft_mpesa.receipt_records import append_record

        self.prepare()
        posting.process(self.receipt)

        def cost():
            with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as queries:
                rows = stk.order_history(self.order.name)
                self.assertTrue(any(row.get("payment_entry") for row in rows))
                return queries.call_count

        cost()
        small = cost()
        for i in range(15):
            append_record(
                REQUEST,
                frappe.generate_hash(length=20),
                company=self.owner.name,
                account=self.bill.name,
                sales_order=self.order.name,
                amount_kes="1.00",
                status="Failed",
                reference=f"TEST{i}",
            )
        self.assertLessEqual(cost(), small + 1)

    def test_separate_advance_ledger(self):
        self.prepare()
        account = frappe.db.get_value(
            "Account", dict(company=self.owner.name, account_type="Payable", is_group=0)
        )
        self.assertTrue(account)
        frappe.db.set_value(
            "Company",
            self.owner.name,
            dict(
                book_advance_payments_in_separate_party_account=1,
                default_advance_received_account=account,
            ),
        )
        frappe.clear_document_cache("Company", self.owner.name)
        posting.process(self.receipt)
        payment = frappe.get_doc("Payment Entry", stk.status(self.key)["payment_entry"])
        self.assertEqual(payment.paid_from, account)
        self.assertEqual(self.order.reload().advance_paid, 200)
