import unittest
from decimal import Decimal

from .checkout import approval_mode, confirmation, retry_delay, split


class CheckoutTests(unittest.TestCase):
    def test_walk_in(self):
        self.assertEqual(split(Decimal("2500"), Decimal("2450")), (Decimal("2450"), Decimal("50")))
        with self.assertRaises(ValueError):
            split(Decimal("20"), Decimal("0"))

    def test_collision(self):
        self.assertTrue(confirmation("TEST1234", "1234", partial=True, matches=1))
        self.assertFalse(confirmation("TEST1234", "1234", partial=True, matches=2))
        self.assertFalse(confirmation("TEST1234", "1234", partial=False, matches=1))
        self.assertTrue(confirmation("TEST1234", "test1234", partial=False, matches=2))

    def test_policy(self):
        self.assertEqual(approval_mode("Maker-checker", "Single approver"), "Single approver")
        self.assertEqual(approval_mode("Maker-checker", ""), "Maker-checker")
        self.assertEqual(retry_delay(1, 3), 1)
        self.assertIsNone(retry_delay(4, 3))
