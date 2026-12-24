from decimal import Decimal
from unittest import TestCase

from .confirmations import check_delay, initial_states, message, next_status
from .settings import DEFAULTS


class ConfirmationTests(TestCase):
    def test_disabled_is_visible_without_queueing(self):
        self.assertEqual(initial_states(DEFAULTS, False), {"sms": "Disabled"})

    def test_partial_payment_and_credit(self):
        text = message("Sample", Decimal(4000), "R1", "INV1", Decimal(6000), Decimal(0))
        self.assertEqual(
            text, "Sample received KES 4,000.00. Ref R1. Invoice INV1. Balance KES 6,000.00."
        )
        excess = message("Sample", Decimal(4500), "R2", "INV2", Decimal(0), Decimal(500))
        self.assertIn("Balance KES 0.00. Credit KES 500.00.", excess)

    def test_only_certain_failures_exhaust_retries(self):
        self.assertEqual(next_status("Failed", 3), "Retries exhausted")
        for outcome in ("Unknown", "Accepted", "Delivered"):
            self.assertEqual(next_status(outcome, 3), outcome)

    def test_uncertain_delivery_backs_off_without_delaying_confirmed_failures(self):
        self.assertEqual(
            [check_delay({"sms": "Unknown"}, i) for i in range(6)], [5, 10, 20, 40, 60, 60]
        )
        self.assertEqual(check_delay({"sms": "Failed", "email": "Accepted"}, 5), 5)
        self.assertIsNone(check_delay({"sms": "Delivered", "email": "Disabled"}, 1))


class DeliveryTests(TestCase):
    def test_companion_action_does_not_enable_customer_contact(self):
        self.assertEqual(initial_states(DEFAULTS, True), {"sms": "Disabled", "extension": "Queued"})

    def test_enabled_channels_are_independent(self):
        policy = dict(DEFAULTS, notifications_email="On", notifications_whatsapp="On")
        self.assertEqual(
            initial_states(policy, False),
            {"sms": "Disabled", "email": "Queued", "whatsapp": "Queued"},
        )

    def test_missing_invoice_balance_cannot_imply_settlement(self):
        with self.assertRaises(ValueError):
            message("Sample", Decimal(150), "R1", "INV1", None, Decimal(0))

    def test_unallocated_receipt_does_not_claim_invoice_payment(self):
        text = message("Sample", Decimal("12.50"), "R1", None, None, Decimal("12.50"))
        self.assertIn("Credit KES 12.50", text)
        self.assertNotIn("Invoice", text)

    def test_confirmed_failure_can_retry_before_limit(self):
        self.assertEqual(next_status("Failed", 2), "Failed")
