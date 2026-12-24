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
