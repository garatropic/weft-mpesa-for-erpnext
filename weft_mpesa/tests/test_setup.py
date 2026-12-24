import unittest
from unittest.mock import patch

import frappe

from .fixtures import company, ledger, sales_documents


def confirm(doc):
    from weft_mpesa.configuration import COMPANY, settings_for
    from weft_mpesa.settings_review import changes, snapshot

    old = frappe.get_doc(doc.doctype, doc.name)
    settings = old if doc.doctype == COMPANY else settings_for(doc.company, doc.environment)
    doc.reviewed_changes = dict(
        changes=changes(snapshot(old), snapshot(doc)),
        document=old.revision,
        revision=settings.revision,
    )
    doc.save()


class TestSetup(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)

    def test_native_fixtures(self):
        first, second = company("A"), company("B")
        self.assertTrue(ledger(first))
        self.assertTrue(ledger(second))
        self.assertNotEqual(ledger(first), ledger(second))
        buyer, invoice, order = sales_documents(first)
        for doc in (invoice, order):
            self.assertEqual(doc.company, first.name)
            self.assertEqual(doc.customer, buyer.name)
            self.assertEqual(doc.grand_total, 500)

    def test_paybills(self):
        from .fixtures import mode, paybill, settings

        owner, other = company("A"), company("B")
        config = settings(owner, fifo_order="Due date")
        payment = mode(owner)
        bill = paybill(owner, payment, shared_account=1, consumer_secret="synthetic-only")
        second = paybill(owner, payment, "123457", shared_account=1, customer_accounts="Credit")
        # A string "0" must not opt a third M-Pesa account into an approved shared ledger.
        with self.assertRaises(frappe.ValidationError):
            paybill(owner, payment, "123461", shared_account="0")
        self.assertIn("Customer references: Credit", second.effective_policy)
        self.assertIn("Customer references: Disabled", bill.effective_policy)
        self.assertIn("FIFO review order: Due date", bill.effective_policy)
        self.assertFalse(bill.meta.has_field("fifo_order"))
        self.assertNotIn("synthetic-only", bill.as_json())
        self.assertEqual(bill.get_password("consumer_secret"), "synthetic-only")
        with self.assertRaises(frappe.ValidationError):
            paybill(owner, payment, "123458", collection_account=ledger(other))
        config.default_paybill = bill.name
        confirm(config)
        self.assertEqual(config.revision, 2)

    def test_scope_and_approval(self):
        from weft_mpesa.configuration import authorized
        from weft_mpesa.routing import credentials_for, receiving_paybill

        from .fixtures import mode, operator, paybill, settings

        self.addCleanup(frappe.set_user, frappe.session.user)
        first, other = company("A"), company("B")
        settings(first)
        settings(other)
        reviewer = operator("weftreviewer", scope=first)
        payment = mode(first)
        foreign = paybill(other, mode(other), "999999")
        staff = operator("weftstaff", "Accounts User")
        manager = operator("weftmanager", scope=first)
        frappe.set_user(manager.name)
        bill = paybill(first, payment)
        self.assertEqual(authorized(bill.doctype, bill.name).company, first.name)
        self.assertNotIn(foreign.name, frappe.get_list(bill.doctype, pluck="name"))
        self.assertEqual(receiving_paybill("Sandbox", bill.shortcode).company, first.name)
        self.assertIsNone(receiving_paybill("Sandbox", foreign.shortcode))
        self.assertIsNone(receiving_paybill("Production", bill.shortcode))
        with self.assertRaises(frappe.PermissionError):
            authorized(foreign.doctype, foreign.name)
        from weft_mpesa.settings_review import decide

        bill.notifications_email = "On"
        bill.save()
        self.assertEqual(bill.revision, 2)
        bill.customer_accounts = "FIFO"
        bill.approve_changes = 1
        with self.assertRaises(frappe.ValidationError):
            bill.save()
        bill.reload()
        bill.customer_accounts = "FIFO"
        confirm(bill)
        self.assertTrue(bill.pending_review)
        self.assertFalse(bill.customer_accounts)
        with self.assertRaises(frappe.PermissionError):
            decide(bill.doctype, bill.name, bill.revision, "approve")
        frappe.set_user(reviewer.name)
        decide(bill.doctype, bill.name, bill.revision, "approve")
        bill.reload()
        self.assertEqual(bill.customer_accounts, "FIFO")
        self.assertFalse(bill.pending_review)
        with self.assertRaises(frappe.ValidationError):
            decide(bill.doctype, bill.name, bill.revision - 1, "approve")
        frappe.set_user(staff.name)
        with self.assertRaises(frappe.PermissionError):
            credentials_for(bill.name)
        with self.assertRaises(frappe.PermissionError):
            authorized(bill.doctype, bill.name)
        with self.assertRaises(frappe.PermissionError):
            bill.save()

    def test_separate_environments(self):
        from .fixtures import mode, paybill, settings

        owner = company("A")
        settings(owner)
        payment = mode(owner)
        sandbox = paybill(owner, payment, consumer_secret="synthetic-original")
        settings(owner, environment="Production")
        live = paybill(
            owner, payment, environment="Production", consumer_secret="synthetic-distinct"
        )
        self.assertNotEqual(
            sandbox.get_password("consumer_secret"), live.get_password("consumer_secret")
        )
        routes = {"stk": "https://payments.example.org/results"}
        with patch.dict(
            frappe.conf,
            weft_sandbox_ingress="a" * 64,
            weft_sandbox_callback_urls=routes,
            weft_sandbox_stk=sandbox.name,
        ):
            sandbox.onload()
            self.assertEqual(sandbox.get_onload("callback_urls"), routes)
            frappe.conf.weft_sandbox_stk = live.name
            live.onload()
            self.assertEqual(live.get_onload("callback_urls"), {})
        sandbox.reload()
        sandbox.consumer_secret = "synthetic-rotated"
        sandbox.save()
        versions = frappe.get_list("Version", filters={"docname": sandbox.name}, pluck="data")
        self.assertTrue(versions)
        self.assertNotIn("synthetic-", str(versions))
        with self.assertRaises(frappe.ValidationError):
            paybill(owner, payment, "123459", shared_account="0")

    def test_reference_resolution(self):
        from decimal import Decimal

        from weft_mpesa.routing import credentials_for, preview

        from .fixtures import mode, paybill, settings

        owner = company("A")
        settings(owner, customer_accounts="Credit")
        bill = paybill(owner, mode(owner), consumer_key="synthetic", consumer_secret="synthetic")
        self.assertEqual(credentials_for(bill.name).environment, "sandbox")
        buyer, invoice, _ = sales_documents(owner)

        def reserve(invoice_name=None):
            return frappe.get_doc(
                dict(
                    doctype="Weft Payment Reference",
                    company=owner.name,
                    customer=buyer.name,
                    invoice=invoice_name,
                )
            ).insert()

        reference = reserve(invoice.name)
        self.assertLessEqual(len(reference.payment_reference), 20)
        self.assertLessEqual(len(reference.stk_reference), 12)

        def action(ref):
            return preview(bill.name, ref, Decimal("500")).action

        self.assertEqual(action(reference.payment_reference), "Reject")
        invoice.submit()
        self.assertEqual(action(reference.payment_reference), "Invoice")
        advance = reserve()
        self.assertEqual(action(advance.payment_reference), "Credit")
        self.assertEqual(action("INVUNKNOWN"), "Reject")
        self.assertEqual(action(advance.payment_reference.lower()), "Reject")
        with self.assertRaises(frappe.ValidationError):
            advance.save()

    def test_routing_constraints(self):
        from .fixtures import mode, paybill, settings

        owner, other = company("A"), company("B")
        config = settings(
            owner, validation_mode="Permissive capture", approval_policy="Single approver"
        )
        settings(other)
        payment = mode(owner)
        bill = paybill(owner, payment, timeout_action="Completed")
        with self.assertRaises(frappe.UniqueValidationError):
            paybill(other, mode(other), bill.shortcode)
        config.validation_mode = "Strict"
        with self.assertRaises(frappe.ValidationError):
            config.save()
        bill.timeout_action = ""
        confirm(bill)
        config.reload()
        config.validation_mode = "Strict"
        confirm(config)
        bill.onload()
        self.assertIn("Validation mode: Strict", bill.effective_policy)

    def test_channel_reference_limits(self):
        from unittest.mock import patch

        from weft_mpesa.weft_m_pesa.doctype.weft_payment_reference import (
            weft_payment_reference as refs,
        )

        with patch.object(
            refs, "authorized", return_value=frappe._dict(company="One", customer="Buyer")
        ):
            for size in (12, 13, 20, 21):
                identifier = "A" * size
                doc = frappe.new_doc("Weft Payment Reference")
                doc.update(dict(company="One", customer="Buyer", invoice=identifier))
                doc.validate()
                self.assertEqual(doc.payment_reference == identifier, size <= 20)
                self.assertEqual(doc.stk_reference == identifier, size <= 12)
                self.assertLessEqual(len(doc.stk_reference), 12)


class TestRegistration(unittest.TestCase):
    def test_desk_registration(self):
        from weft_mpesa.paybill_setup import register_urls, validate_credentials

        from .fixtures import mode, operator, paybill, settings

        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        owner = company("REG")
        settings(owner, paused=1)
        payment = mode(owner)
        manager = operator("regmanager", scope=owner)
        staff = operator("regstaff", "Accounts User")
        frappe.set_user(manager.name)
        bill = paybill(
            owner,
            payment,
            consumer_key="sample",
            consumer_secret="sample",
            callback_base_url="https://payments.example.org",
        )
        bill.onload()
        urls = bill.get_onload("callback_urls")
        self.assertEqual(set(urls), {"validation", "confirmation", "stk"})
        revision = bill.get_onload("registration")["revision"]
        with patch("weft_mpesa.paybill_setup.check", return_value="authenticated") as auth:
            with (
                patch("weft_mpesa.paybill_setup.isolated", return_value=True),
                self.assertRaises(frappe.ValidationError),
            ):
                validate_credentials(bill.name, bill.revision)
            with self.assertRaises(frappe.ValidationError):
                validate_credentials(bill.name, bill.revision + 1)
            frappe.set_user(staff.name)
            with self.assertRaises(frappe.PermissionError):
                validate_credentials(bill.name, bill.revision)
            frappe.set_user(manager.name)
            self.assertEqual(validate_credentials(bill.name, bill.revision), "authenticated")
            auth.assert_called_once()
            self.assertIsNone(auth.call_args.args[0].passkey)
        from weft_mpesa.daraja.registration import Registration
        from weft_mpesa.paybill_setup import reconcile_registration

        with patch(
            "weft_mpesa.paybill_setup.register", return_value=Registration("Unknown", "HTTP 500")
        ) as failed:
            self.assertEqual(register_urls(bill.name, revision), "Unknown")
            bill.reload()
            bill.onload()
            state = bill.get_onload("registration")
            self.assertTrue(state["attempted"])
            self.assertEqual(state["code"], "HTTP 500")
            with self.assertRaises(frappe.ValidationError):
                register_urls(bill.name, state["revision"])
            failed.assert_called_once()
            reconcile_registration(bill.name, state["revision"], "absent")
            bill.reload()
            bill.onload()
            revision = bill.get_onload("registration")["revision"]

        with patch(
            "weft_mpesa.paybill_setup.register", return_value=Registration("Accepted", "HTTP 200")
        ) as provider:
            frappe.set_user(staff.name)
            with self.assertRaises(frappe.PermissionError):
                register_urls(bill.name, revision)
            frappe.set_user(manager.name)
            with self.assertRaises(frappe.ValidationError):
                register_urls(bill.name, "stale")
            self.assertEqual(register_urls(bill.name, revision), "Accepted")
            bill.reload()
            bill.onload()
            self.assertEqual(bill.get_onload("registration")["status"], "Accepted")
            with self.assertRaises(frappe.ValidationError):
                register_urls(bill.name, revision)
            provider.assert_called_once()
            self.assertEqual(
                provider.call_args.args[1:], (urls["validation"], urls["confirmation"], "Cancelled")
            )


class TestSettingsReview(unittest.TestCase):
    def test_policy_is_pinned_and_activation_is_separate(self):
        from weft_mpesa.settings_review import decide

        from .fixtures import operator, settings

        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, frappe.session.user)
        owner = company("REV")
        manager = operator("reviewmanager", scope=owner)
        reviewer = operator("reviewsecond", scope=owner)
        config = settings(owner, paused=1, approval_policy="Multi-stage")
        config.approval_policy = "Single approver"
        confirm(config)
        self.assertEqual(config.approval_policy, "Multi-stage")
        frappe.set_user(manager.name)
        decide(config.doctype, config.name, config.revision, "approve")
        config.reload()
        self.assertEqual(config.approval_policy, "Multi-stage")
        with self.assertRaises(frappe.PermissionError):
            decide(config.doctype, config.name, config.revision, "approve")
        frappe.set_user(reviewer.name)
        decide(config.doctype, config.name, config.revision, "approve")
        config.reload()
        self.assertEqual(config.approval_policy, "Single approver")
        self.assertTrue(config.paused)
        config.paused = 0
        confirm(config)
        self.assertFalse(config.paused)
        config.paused = 1
        config.save()
        self.assertTrue(config.paused)
        live = settings(owner, environment="Production", paused=1)
        live.paused = 0
        with self.assertRaises(frappe.ValidationError):
            confirm(live)

    def test_registration_requires_paused_company(self):
        from weft_mpesa.paybill_setup import register_urls

        from .fixtures import mode, paybill, settings

        self.addCleanup(frappe.db.rollback)
        owner = company("RDY")
        settings(owner, paused=0)
        bill = paybill(owner, mode(owner), callback_base_url="https://pay.example.org")
        bill.onload()
        state = bill.get_onload("registration")
        self.assertEqual(state["reason"], "pause")
        with patch("weft_mpesa.paybill_setup.register") as provider:
            with self.assertRaises(frappe.ValidationError):
                register_urls(bill.name, state["revision"])
            provider.assert_not_called()
