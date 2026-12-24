import unittest
from decimal import Decimal as D

from .advances import Balance, eligible_order, permits_prompt, split


class TestAdvances(unittest.TestCase):
    def test_reserve_once(self):
        before = Balance(D(100000), D(20000), D(30000))
        self.assertEqual(before.available, D(50000))
        self.assertEqual(before.available, Balance(D(100000), D(50000), D(0)).available)
        self.assertEqual(split(D(30000), D(20000)), (D(20000), D(10000)))
        self.assertEqual(Balance(D(20), D(30), D(0)).available, 0)

    def test_invalid(self):
        for value in (D(-1), D("NaN"), D("1.001"), 1.0):
            with self.assertRaises(ValueError):
                Balance(value, D(0), D(0))  # type: ignore[arg-type]


class OrderTests(unittest.TestCase):
    def test_full_deposit_without_splits(self):
        self.assertTrue(permits_prompt(500, D(500), 500, False))

    def test_partial_deposit_requires_permission(self):
        self.assertFalse(permits_prompt(200, D(500), 500, False))
        self.assertTrue(permits_prompt(200, D(500), 500, True))

    def test_amount_above_available_after_reservation(self):
        balance = Balance(D(500), D(0), D(200))
        self.assertFalse(permits_prompt(301, balance.available, 500, True))
        self.assertTrue(permits_prompt(300, balance.available, 500, True))

    def test_cap_applies_even_to_full_balance(self):
        self.assertFalse(permits_prompt(500, D(500), 499, False))

    def test_non_positive_phone_amount(self):
        for value in (0, -1):
            self.assertFalse(permits_prompt(value, D(10), 10, True))

    def test_boolean_is_not_one_shilling(self):
        self.assertFalse(permits_prompt(True, D(10), 10, True))

    def test_fractional_balance_cannot_round_up(self):
        self.assertFalse(permits_prompt(11, D("10.90"), 20, True))

    def test_partial_billing_keeps_order_open(self):
        self.assertTrue(eligible_order(True, "KES", False, "To Bill", D("99.9")))

    def test_finished_or_suspended_order(self):
        for status in ("Closed", "Cancelled", "On Hold", "Stopped", "Completed"):
            with self.subTest(status=status):
                self.assertFalse(eligible_order(True, "KES", False, status, D(0)))

    def test_fully_billed_order(self):
        self.assertFalse(eligible_order(True, "KES", False, "To Bill", D(100)))

    def test_draft_order(self):
        self.assertFalse(eligible_order(False, "KES", False, "Draft", D(0)))

    def test_return_order(self):
        self.assertFalse(eligible_order(True, "KES", True, "To Bill", D(0)))

    def test_foreign_currency(self):
        self.assertFalse(eligible_order(True, "USD", False, "To Bill", D(0)))
