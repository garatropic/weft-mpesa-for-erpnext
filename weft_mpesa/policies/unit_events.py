import unittest
from datetime import UTC, date, datetime

from .reconciliation import event_allowed


class EventDateTests(unittest.TestCase):
    day = date(2026, 3, 12)

    def test_before_kenyan_midnight(self):
        self.assertFalse(event_allowed(self.day, datetime(2026, 3, 11, 20, 59, 59, tzinfo=UTC)))

    def test_midnight_inclusive(self):
        self.assertTrue(event_allowed(self.day, datetime(2026, 3, 11, 21, tzinfo=UTC)))

    def test_next_day_blocked(self):
        self.assertFalse(event_allowed(date(2026, 3, 13), datetime(2026, 3, 11, 21, 1, tzinfo=UTC)))

    def test_requires_explicit_timezone(self):
        with self.assertRaises(ValueError):
            event_allowed(self.day, datetime(2026, 3, 12))
