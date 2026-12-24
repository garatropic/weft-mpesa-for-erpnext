import unittest
from decimal import Decimal as D

from .daily import Evidence, Pool, classify


class TestDaily(unittest.TestCase):
    def test_matching(self):
        a = D("12.50")
        for evidence, expected in [
            (Evidence(None, a), "Missing statement"),
            (Evidence(a, None), "Missing receipt"),
            (Evidence(a, a, 2), "Ambiguous"),
            (Evidence(a, D("12"), 2), "Ambiguous"),
            (Evidence(None, None, stk=True), "Unresolved STK"),
            (Evidence(a, D("12")), "Amount discrepancy"),
            (Evidence(a, a, linked=True), "Matched"),
        ]:
            self.assertEqual(classify(evidence)[0], expected)
        self.assertEqual(classify(Evidence(a, None, stk=True))[1], "Verify STK")
        self.assertEqual(classify(Evidence(a, a, 1))[1], "Match Payment Entry")

    def test_pending_and_posted_fee(self):
        pool = Pool(D(250000), D(100000), D(500), D(99500), D(0))
        self.assertTrue(pool.permits(D(250500), D(500)))
        self.assertTrue(pool.permits(D(250000), D(0)))
        self.assertFalse(pool.permits(D(250000), D(500)))
        self.assertEqual(pool.remaining, D(250000))
