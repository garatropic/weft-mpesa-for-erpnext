import unittest
from decimal import Decimal as D

from .advances import Balance, split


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
