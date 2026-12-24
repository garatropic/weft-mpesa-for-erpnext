"""Statement validation must reject a bad import before any ledger operation."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import TestCase

from .reconciliation import EAT, HEADER, outcome, parse_statement, window

DAY = date(2026, 1, 1)
ROW = "123460,PAY0001,2026-01-01,Payment,25.10,INV1"
FEE = "123460,FEE001,2026-01-01,Fee,-1,"


def parse(*lines, start=None, end=None):
    return parse_statement("\n".join((HEADER, *lines)), "123460", start, end)


class StatementTests(TestCase):
    def test_report_all_out_of_period_lines(self):
        with self.assertRaisesRegex(
            ValueError, "Line 2: outside selected period\nLine 3: outside selected period"
        ):
            parse(ROW, FEE, start=date(2026, 1, 2), end=date(2026, 1, 3))

    def test_inclusive_period_uses_kenyan_date(self):
        line = ROW.replace("2026-01-01", "2025-12-31T21:00:00Z")
        payment, fee = parse(line, FEE, start=DAY, end=DAY)
        self.assertEqual(payment.date.date(), DAY)
        self.assertEqual((payment.amount, fee.amount), (Decimal("25.10"), -1))

    def test_end_date_excludes_next_kenyan_day(self):
        with self.assertRaisesRegex(ValueError, "outside selected period"):
            parse(ROW.replace("2026-01-01", "2026-01-01T21:00:00Z"), end=DAY)

    def test_header_cannot_swap_fields(self):
        with self.assertRaisesRegex(ValueError, "column headings"):
            parse_statement(HEADER.replace("code,date", "date,code") + "\n" + ROW, "123460")

    def test_empty_import(self):
        with self.assertRaisesRegex(ValueError, "no activity"):
            parse("")

    def test_input_byte_limit_uses_utf8(self):
        with self.assertRaisesRegex(ValueError, "smaller statements"):
            parse("é" * 128000)

    def test_row_limit(self):
        self.assertEqual(len(parse(*([ROW] * 500))), 500)
        with self.assertRaisesRegex(ValueError, "500 rows"):
            parse(*([ROW] * 501))

    def test_do_not_echo_untrusted_fields(self):
        with self.assertRaisesRegex(ValueError, "^Line 2: unknown activity type$"):
            parse(ROW.replace("Payment", "untrusted"))

    def test_extra_column_rejected(self):
        with self.assertRaisesRegex(ValueError, "six columns"):
            parse(FEE + ",extra")

    def test_preserve_quoted_reference(self):
        self.assertEqual(parse(ROW.replace("INV1", '"Invoice,1"'))[0].reference, "Invoice,1")

    def test_do_not_silently_trim_reference(self):
        with self.assertRaises(ValueError):
            parse(ROW + " ")

    def test_first_pull_looks_back_two_days(self):
        now = datetime(2026, 1, 5, 10, tzinfo=EAT)
        self.assertEqual(window(now, None), (now - timedelta(hours=48), False))

    def test_future_cursor_does_not_skip_recent_rows(self):
        now = datetime(2026, 1, 5, 10, tzinfo=EAT)
        self.assertEqual(
            window(now, now + timedelta(hours=1)), (now - timedelta(minutes=15), False)
        )


class MatchingTests(TestCase):
    def test_conflict_precedes_replay(self):
        self.assertEqual(
            outcome("Conflict", duplicate=True, has_entry=True, reference="INV1", created=False),
            "Conflict",
        )

    def test_duplicate_is_not_a_second_match(self):
        self.assertEqual(
            outcome("Verified", duplicate=True, has_entry=False, reference="INV1", created=False),
            "Duplicate row",
        )

    def test_existing_entry_requires_review(self):
        self.assertEqual(
            outcome("Verified", duplicate=False, has_entry=True, reference="", created=False),
            "Check Payment Entry",
        )

    def test_missing_target_requires_review(self):
        self.assertEqual(
            outcome("Verified", duplicate=False, has_entry=False, reference="", created=False),
            "Missing reference",
        )

    def test_import_does_not_verify_money(self):
        for created, label in [(True, "New · verify"), (False, "Awaiting verification")]:
            self.assertEqual(
                outcome(
                    "Reported", duplicate=False, has_entry=False, reference="INV1", created=created
                ),
                label,
            )
