import unittest
from decimal import Decimal

from .settings import DEFAULTS
from .simulation import simulate


class TestSimulation(unittest.TestCase):
    def test_both_channels(self):
        invoice, deposit = simulate("Test", "Paybill", DEFAULTS)
        self.assertEqual((invoice.action, invoice.remaining), ("Invoice", 0))
        self.assertEqual((deposit.applied, deposit.remaining, deposit.credit), (2000, 2000, 0))
        till, deposit = simulate(
            "Test", "Till", dict(DEFAULTS, max_kes=50, partial_payments="Reject")
        )
        self.assertEqual((till.action, till.applied, till.reference), ("Review", 0, ""))
        self.assertEqual((deposit.amount, deposit.remaining), (Decimal(50), 0))

    def test_unavailable(self):
        for settings in (
            dict(DEFAULTS, c2b="Disabled", stk="Disabled"),
            dict(DEFAULTS, c2b="Disabled", max_kes=0),
        ):
            with self.assertRaises(ValueError):
                simulate("Test", "Till", settings)
