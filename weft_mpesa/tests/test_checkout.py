"""Native checkout and isolation tests on a disposable ERPNext site."""

import unittest
from dataclasses import replace
from decimal import Decimal

import frappe
from frappe.utils import now_datetime, today

from weft_mpesa import checkout, checkout_search
from weft_mpesa.controls import ACCESS, CLAIM
from weft_mpesa.daraja.evidence import Receipt
from weft_mpesa.payment_scope import scope
from weft_mpesa.receipts import verify_and_store

from .fixtures import company, ledger, mode, paybill, sales_documents, settings


class TestCheckout(unittest.TestCase):
    def setUp(self):
        self.addCleanup(frappe.db.rollback)
        kind = "POS Invoice"
        if frappe.get_meta("Sales Invoice").has_field("is_created_using_pos"):
            if self._testMethodName == "test_sales_invoice_checkout":
                kind = "Sales Invoice"
            frappe.db.set_single_value("POS Settings", "invoice_type", kind)
        elif self._testMethodName == "test_sales_invoice_checkout":
            self.skipTest("Sales Invoice checkout requires ERPNext v16")
        owner = company("PS")
        settings(owner, paused=0)
        payment = mode(owner)
        self.bill = paybill(owner, payment, shared_account=1)
        customer, invoice, _ = sales_documents(owner)
        warehouse = frappe.db.get_value("Warehouse", dict(company=owner.name, is_group=0))
        profile = frappe.get_doc(
            dict(
                doctype="POS Profile",
                name="Weft checkout",
                company=owner.name,
                currency="KES",
                cost_center=owner.cost_center,
                warehouse=warehouse,
                customer=customer.name,
                selling_price_list=invoice.selling_price_list,
                territory=customer.territory,
                income_account=owner.default_income_account,
                expense_account=owner.default_expense_account,
                write_off_account=owner.write_off_account,
                write_off_cost_center=owner.cost_center,
                payments=[dict(mode_of_payment=payment.name, default=1)],
            )
        ).insert()
        frappe.get_doc(
            dict(
                doctype="POS Opening Entry",
                period_start_date=now_datetime(),
                posting_date=today(),
                user=frappe.session.user,
                pos_profile=profile.name,
                company=owner.name,
                balance_details=[dict(mode_of_payment=payment.name, opening_amount=0)],
            )
        ).submit()
        self.sale = frappe.get_doc(
            dict(
                doctype=kind,
                is_created_using_pos=int(kind == "Sales Invoice"),
                company=owner.name,
                is_pos=1,
                pos_profile=profile.name,
                customer=customer.name,
                currency="KES",
                conversion_rate=1,
                price_list_currency="KES",
                plc_conversion_rate=1,
                posting_date=today(),
                due_date=today(),
                selling_price_list=invoice.selling_price_list,
                items=[dict(item_code=invoice.items[0].item_code, qty=1, rate=500)],
                payments=[dict(mode_of_payment=payment.name, account=ledger(owner), amount=500)],
            )
        ).insert()
        self.grant = frappe.get_doc(
            dict(
                doctype=ACCESS,
                actor=frappe.session.user,
                company=owner.name,
                account=self.bill.name,
                profile=profile.name,
                can_view=1,
                can_claim=1,
                identity_type="Individual",
            )
        ).insert()
        evidence = Receipt("sandbox", "TESTCODE12", self.bill.shortcode, Decimal("550"), "")
        self.key = verify_and_store(evidence, lookup=lambda *_: replace(evidence)).receipt

    def context(self):
        return scope(self.sale.doctype, self.sale.name, self.bill.name, "can_claim", lock=True)

    def test_sales_invoice_checkout(self):
        self.assertEqual(self.sale.doctype, "Sales Invoice")
        self._complete_sale()

    def test_reservation_to_native_payment(self):
        self._complete_sale()

    def _complete_sale(self):
        ctx = self.context()
        self.assertEqual(len(checkout_search.search(ctx, "", 0, 10)), 1)
        with self.assertRaises(frappe.ValidationError):
            checkout.reserve(ctx, self.key, "WRONG")
        held = checkout.reserve(ctx, self.key, "TESTCODE12")
        self.assertEqual(held["excess"], "50.00")
        self.assertFalse(checkout_search.search(ctx, "", 0, 10))
        with self.assertRaises(frappe.ValidationError):
            checkout.reserve(ctx, self.key, "TESTCODE12")
        from weft_mpesa.api.v1 import payments

        args = dict(
            kind=self.sale.doctype,
            sale=self.sale.name,
            account=self.bill.name,
            reservation=self.key,
            generation=held["generation"],
            idempotency_key="match-replay",
        )
        original = payments.match(**args)
        state = payments.checkout_state(self.sale.doctype, self.sale.name, self.bill.name)
        self.assertEqual(state["mode_applied"], "500.00")
        self.sale.reload().submit()
        self.assertEqual(payments.match(**args), original)
        with self.assertRaises(frappe.ValidationError):
            payments.release(**{**args, "idempotency_key": "stale-release"})
        claim = frappe.get_doc(CLAIM, self.key)
        self.assertEqual(claim.status, "Completed")
        self.assertTrue(claim.payment_row)
        self.assertFalse(frappe.db.exists("Payment Entry", dict(reference_no="TESTCODE12")))

    def test_policy_blocks_unapproved_claim(self):
        ctx = self.context()
        frappe.db.set_value(
            ctx.settings.doctype,
            ctx.settings.name,
            dict(excess_review=1, excess_approval="Maker-checker"),
        )
        ctx = self.context()
        held = checkout.reserve(ctx, self.key, "TESTCODE12")
        matched = checkout.change(ctx, self.key, held["generation"], "match")
        self.assertEqual(matched["status"], "Awaiting approval")
        from weft_mpesa import checkout_submit, posting_workflow

        self.assertFalse(posting_workflow.available(frappe.get_doc(CLAIM, self.key)))
        with self.assertRaises(frappe.ValidationError):
            checkout_submit.before_submit(self.sale)

    def test_release_and_revocation(self):
        ctx = self.context()
        held = checkout.reserve(ctx, self.key, "TESTCODE12")
        checkout.change(ctx, self.key, held["generation"], "release")
        checkout.reserve(ctx, self.key, "TESTCODE12")
        with self.assertRaises(frappe.PermissionError):
            checkout.change(ctx, self.key, held["generation"], "renew")
        frappe.db.set_value(ACCESS, self.grant.name, "enabled", 0)
        with self.assertRaises(frappe.PermissionError):
            self.context()

    def test_api_idempotency_and_scope(self):
        from weft_mpesa.api.v1 import accounts, payments

        args = dict(kind=self.sale.doctype, sale=self.sale.name, account=self.bill.name)
        self.assertEqual(
            accounts.list_available(self.sale.doctype, self.sale.name)[0]["account"], self.bill.name
        )
        self.assertEqual(payments.search(**args)[0]["receipt"], self.key)
        request = dict(**args, receipt=self.key, code="TESTCODE12", idempotency_key="checkout-key")
        first = payments.reserve(**request)
        self.assertEqual(first, payments.reserve(**request))
        with self.assertRaises(frappe.TimestampMismatchError):
            payments.reserve(**{**request, "code": "OTHER"})
        frappe.db.set_value(ACCESS, self.grant.name, "can_claim", 0)
        with self.assertRaises(frappe.PermissionError):
            payments.reserve(**request)
        frappe.db.set_value(ACCESS, self.grant.name, "can_view", 0)
        with self.assertRaises(frappe.PermissionError):
            payments.search(**args)

    def test_lookup_query_budget(self):
        from unittest.mock import patch

        ctx = self.context()

        def count(size):
            with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as queries:
                self.assertEqual(len(checkout_search.search(ctx, "", 0, 20)), size)
                return queries.call_count

        count(1)
        small = count(1)
        for i in range(8):
            receipt = Receipt("sandbox", f"LOOKUP000{i}", self.bill.shortcode, Decimal("500"), "")
            verify_and_store(receipt, lookup=lambda *_, r=receipt: replace(r))
        self.assertLessEqual(count(9), small + 1)

    def test_partial_match_prioritizes_balance_and_preserves_excess(self):
        ctx = self.context()
        keys = []
        for i, amount in enumerate(("150", "350", "500")):
            receipt = Receipt("sandbox", f"SPLIT000{i}", self.bill.shortcode, Decimal(amount), "")
            keys.append(verify_and_store(receipt, lookup=lambda *_, r=receipt: replace(r)).receipt)
        partial = checkout.reserve(ctx, keys[0], "SPLIT0000")
        checkout.change(ctx, keys[0], partial["generation"], "match")
        options = checkout_search.search(ctx, "", 0, 20)
        self.assertEqual(options[0]["receipt"], keys[1])
        rest = checkout.reserve(ctx, keys[2], "SPLIT0002")
        self.assertEqual((rest["applied"], rest["excess"]), ("350.00", "150.00"))
        checkout.change(ctx, keys[2], rest["generation"], "match")
        self.sale.reload().submit()
        rows = [frappe.get_doc(CLAIM, key) for key in (keys[0], keys[2])]
        self.assertEqual(rows[0].payment_row, rows[1].payment_row)
        self.assertTrue(all(r.status == "Completed" for r in rows))

    def test_revoked_grant_does_not_allow_manual_tender(self):
        from weft_mpesa.checkout_submit import before_submit

        frappe.db.set_value(ACCESS, self.grant.name, "enabled", 0)
        with self.assertRaises(frappe.ValidationError):
            before_submit(self.sale)

    def test_changed_ledger_requires_review(self):
        from weft_mpesa.checkout_submit import before_submit

        ctx = self.context()
        held = checkout.reserve(ctx, self.key, "TESTCODE12")
        checkout.change(ctx, self.key, held["generation"], "match")
        self.sale.payments[0].account = "OTHER-LEDGER"
        with self.assertRaisesRegex(frappe.ValidationError, "collection account"):
            before_submit(self.sale)

    def test_shift_reconciliation_and_unlink(self):
        from weft_mpesa import shift

        self._complete_sale()
        closing = frappe._dict(
            company=self.sale.company,
            pos_profile=self.sale.pos_profile,
            name="TEST-CLOSE",
            pos_transactions=[frappe._dict(pos_invoice=self.sale.name)],
            payment_reconciliation=[
                frappe._dict(mode_of_payment=self.bill.mode_of_payment, difference=-10)
            ],
        )
        shift.link(closing)
        claim = frappe.get_doc(CLAIM, self.key)
        self.assertEqual(claim.closing_entry, closing.name)
        self.assertEqual(Decimal(claim.shift_difference), Decimal("-10"))
        shift.unlink(closing)
        self.assertFalse(claim.reload().closing_entry)

    def test_split_policy_covers_prompts(self):
        from weft_mpesa.api.v1 import stk

        frappe.db.set_value(ACCESS, self.grant.name, "can_prompt", 1)
        frappe.db.set_value(ACCESS, self.grant.name, "allow_split", 0)
        with self.assertRaisesRegex(frappe.ValidationError, "Split payments"):
            stk.request(
                self.sale.doctype,
                self.sale.name,
                self.bill.name,
                "0700000000",
                100,
                "split-disabled",
            )

    def test_account_listing_query_budget(self):
        from unittest.mock import patch

        from weft_mpesa.api.v1 import accounts

        def count(size):
            with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as queries:
                result = accounts.list_available(self.sale.doctype, self.sale.name)
                self.assertEqual(len(result), size)
            return queries.call_count

        count(1)
        small = count(1)
        owner = frappe.get_doc("Company", self.sale.company)
        payment = frappe.get_doc("Mode of Payment", self.bill.mode_of_payment)
        for code in ("123481", "123482"):
            grant = frappe.copy_doc(self.grant)
            grant.account = paybill(owner, payment, code, shared_account=1).name
            grant.insert()
        self.assertLessEqual(count(3), small + 1)
