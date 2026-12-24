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


class ReceiptClaims(unittest.TestCase):
    def test_partial_payment_preserves_amount(self):
        self.assertEqual(split(Decimal("150.25"), Decimal(500)), (Decimal("150.25"), Decimal(0)))

    def test_reject_invalid_precision_on_either_side(self):
        for invalid in (Decimal("NaN"), Decimal("0.001"), Decimal("-1")):
            with self.assertRaises(ValueError):
                split(invalid, Decimal(100))
            with self.assertRaises(ValueError):
                split(Decimal(100), invalid)

    def test_non_ascii_lookalike_does_not_match(self):
        self.assertFalse(confirmation("TEST1234", "TEST１２３４", partial=True, matches=1))

    def test_three_digits_are_not_a_partial_code(self):
        self.assertFalse(confirmation("TEST1234", "234", partial=True, matches=1))

    def test_retry_delay_capped_even_for_large_configuration(self):
        self.assertEqual(retry_delay(10, 100), 60)
        self.assertIsNone(retry_delay(11, 100))
