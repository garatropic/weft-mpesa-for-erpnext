import unittest
from dataclasses import replace
from decimal import Decimal

from .references import Target, decide, fits_prompt, invoice_reference, valid_reference
from .settings import resolve

INVOICE = Target("One", "INV1", "Buyer", "INV-1", Decimal("500"))


class TestReferences(unittest.TestCase):
    def check(self, action, target=INVOICE, amount="500", **settings):
        result = decide("One", target.reference, Decimal(amount), [target], resolve(settings))
        self.assertEqual((result.action, result.reference), (action, target.reference))

    def test_amounts(self):
        self.check("Invoice")
        self.check("Invoice", amount="10.01")
        self.check("Invoice plus credit", amount="501")
        self.check("Reject", amount="499", partial_payments="Reject")
        self.check("Reject", amount="501", overpayments="Reject")
        for amount in ("0", "-1", "NaN", "Infinity", "0.001", "150001"):
            self.check("Reject", amount=amount)
        settled = replace(INVOICE, balance=Decimal(0))
        self.check("Reject", settled)
        self.check("Credit", settled, settled_invoices="Advance")

    def test_reject_invalid(self):
        for changes in (
            dict(submitted=False),
            dict(is_return=True),
            dict(company="Two"),
            dict(currency="USD"),
            dict(allowed=False),
            dict(reference="CUS1"),
            dict(reference="INV-1"),
        ):
            self.check("Reject", replace(INVOICE, **changes), customer_accounts="FIFO")
        for targets in ([], [INVOICE, INVOICE]):
            self.assertEqual(
                decide("One", "INV1", Decimal(1), targets, resolve({})).action, "Reject"
            )
        for limit in (12, 20):
            self.assertTrue(valid_reference("A" * limit, limit))
            self.assertFalse(valid_reference("A" * (limit + 1), limit))
            self.assertFalse(valid_reference("Ä", limit))

    def test_customer_and_inheritance(self):
        customer = Target("One", "CUS1", "Buyer")
        self.check("Reject", customer)
        self.check("Reject", replace(customer, reference="INV1"), customer_accounts="Credit")
        for mode in ("Credit", "FIFO"):
            self.check(mode, customer, customer_accounts=mode)
        defaults = resolve({"customer_accounts": "FIFO"})
        self.assertEqual(resolve(defaults, {"customer_accounts": ""}), defaults)
        self.assertEqual(
            resolve(defaults, {"customer_accounts": "Disabled"})["customer_accounts"],
            "Disabled",
        )
        for changes in (
            dict(timeout_action="Completed"),
            dict(cutoff_hour=24),
            dict(max_kes=0),
            dict(posting="Always"),
        ):
            with self.assertRaises(ValueError):
                resolve(defaults, changes)

    def test_strict_and_permissive_validation(self):
        permissive = resolve(
            {"validation_mode": "Permissive capture", "timeout_action": "Completed"}
        )
        self.assertEqual(permissive["timeout_action"], "Completed")
        with self.assertRaises(ValueError):
            resolve(permissive, {"validation_mode": "Strict"})
        self.check("Reject", c2b="Disabled")
        self.check("Reject", max_kes=499)


class TestChannelLimits(unittest.TestCase):
    def test_prompt_limit(self):
        self.assertTrue(fits_prompt("A" * 12))

    def test_prompt_alias_needed(self):
        self.assertFalse(fits_prompt("A" * 13))
        self.assertTrue(invoice_reference("A" * 13))

    def test_invoice_limit(self):
        self.assertTrue(invoice_reference("A" * 20))

    def test_long_invoice_needs_alias(self):
        self.assertFalse(invoice_reference("A" * 21))

    def test_reserved_names_cannot_be_invoice_references(self):
        for prefix in ("cus", "WIV", "Wst"):
            self.assertFalse(invoice_reference(prefix + "123"))
