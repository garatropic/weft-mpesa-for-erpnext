import unittest
from decimal import Decimal

from .finance import amount, available, balances


class TestFinanceRules(unittest.TestCase):
    def test_precision(self):
        for bad in ("0", "-10", "1.001", "1e4", "NaN", " 1", 0.1):
            with self.assertRaises(ValueError):
                amount(bad)
        self.assertEqual(amount("15.01"), Decimal("15.01"))

    def test_bounds(self):
        self.assertEqual(available(*(Decimal(v) for v in ("10000", "1500", "4000", "1500"))), 2500)
        self.assertEqual(available(*(Decimal(v) for v in ("2000", "1500", "4000", "0"))), 500)
        with self.assertRaises(ValueError):
            balances({}, {"A": amount("501")}, {"A": amount("500")}, amount("600"))


class AllocationChanges(unittest.TestCase):
    def test_reduce_invoice_allocation(self):
        self.assertEqual(
            balances({"A": Decimal(500)}, {"A": Decimal(350)}, {"A": Decimal(0)}, Decimal(200)),
            ({"A": Decimal(150)}, Decimal(350)),
        )

    def test_move_credit_between_invoices(self):
        self.assertEqual(
            balances(
                {"A": Decimal(500)},
                {"B": Decimal(600)},
                {"A": Decimal(0), "B": Decimal(800)},
                Decimal(100),
            ),
            ({"A": Decimal(500), "B": Decimal(200)}, Decimal(0)),
        )

    def test_full_reversal_reopens_invoice(self):
        self.assertEqual(
            balances({"A": Decimal(500)}, {}, {"A": Decimal(0)}, Decimal(200)),
            ({"A": Decimal(500)}, Decimal(700)),
        )

    def test_unchanged_distribution_is_not_an_operation(self):
        old = {"A": Decimal(100)}
        with self.assertRaises(ValueError):
            balances(old, old.copy(), {"A": Decimal(0)}, Decimal(100))

    def test_insufficient_credit_even_when_invoice_can_accept(self):
        with self.assertRaises(ValueError):
            balances({}, {"A": Decimal("100.01")}, {"A": Decimal(500)}, Decimal(100))

    def test_reserved_credit_never_goes_negative(self):
        self.assertEqual(available(Decimal(700), Decimal(0), Decimal(80), Decimal(120)), 0)

    def test_prior_refund_caps_remaining_credit(self):
        self.assertEqual(available(Decimal(200), Decimal(120), Decimal(200), Decimal(0)), 80)
