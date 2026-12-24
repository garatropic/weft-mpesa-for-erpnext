import unittest
from dataclasses import replace
from datetime import date
from decimal import Decimal as D

from .allocation import Invoice, Scope, allocate
from .settings import resolve

SCOPE = Scope("Company", "Buyer", "Receivable")
A = Invoice("A", SCOPE, D("10000"), date(2025, 1, 1), date(2025, 3, 1))
B = Invoice("B", SCOPE, D("500"), date(2025, 1, 15), date(2025, 2, 1))
FIFO = resolve({"customer_accounts": "FIFO"})


class TestAllocation(unittest.TestCase):
    def test_explicit_invoice_does_not_spill(self):
        for amount, outstanding, credit in [
            ("4000", "6000", "0"),
            ("12000", "0", "2000"),
            ("0.01", "9999.99", "0"),
        ]:
            plan = allocate(D(amount), SCOPE, [A, B], FIFO, explicit_invoice="A")
            self.assertEqual(
                (plan.invoice, plan.remaining, plan.unallocated), ("A", D(outstanding), D(credit))
            )
            self.assertEqual(plan.applied + plan.unallocated, D(amount))
        plan = allocate(D(12), SCOPE, [B, replace(A, outstanding=D(0))], FIFO, explicit_invoice="A")
        self.assertTrue(plan.review)
        self.assertEqual(plan.unallocated, D(12))

    def test_review_order_is_company_only(self):
        due = resolve({**FIFO, "fifo_order": "Due date"})
        with self.assertRaises(ValueError):
            resolve(due, {"fifo_order": "Posting date"})
        for policy, expected in [(FIFO, ("A", "B", "C", "D")), (due, ("B", "C", "A", "D"))]:
            rows = [replace(B, name="D", due=None), replace(B, name="C"), B, A]
            plan = allocate(D(100), SCOPE, rows, policy)
            self.assertEqual(plan.candidates, expected)
            self.assertEqual(plan.applied, 0)
            self.assertEqual(plan.unallocated, 100)

    def test_limits(self):
        rows = [replace(B, scope=replace(SCOPE, **{k: "Other"})) for k in vars(SCOPE)]
        rows.extend(
            [replace(B, is_return=True), replace(B, submitted=False), replace(B, allowed=False)]
        )
        self.assertEqual(allocate(D(12), SCOPE, rows, FIFO).unallocated, 12)
        self.assertEqual(allocate(D(12), SCOPE, [*rows, A], FIFO).invoice, "A")
        for policy in (
            resolve({"customer_accounts": "Credit"}),
            {**FIFO, "posting": "Review first"},
        ):
            self.assertEqual(allocate(D(12), SCOPE, [A], policy).unallocated, 12)
        for amount in [0.1, D("NaN"), D("1.111"), D(0)]:
            with self.assertRaises(ValueError):
                allocate(amount, SCOPE, [A], FIFO)  # type: ignore[arg-type]
