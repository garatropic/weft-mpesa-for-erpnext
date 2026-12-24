import unittest
from decimal import Decimal as D

from .eligible import Reservation, eligible


class TestReservations(unittest.TestCase):
    def test_replay_and_transition(self):
        hold = Reservation("A", D(6000))
        self.assertEqual(eligible(D(10000), (hold, hold)), eligible(D(4000), ()))
        self.assertEqual(eligible(D(4000), (hold,)), D(0))

    def test_separate_caps(self):
        holds = (Reservation("A", D(2000), "deposit"), Reservation("B", D(3000)))
        for balance, expected in [(10000, 4000), (7000, 2000)]:
            self.assertEqual(
                eligible(D(balance), holds, request="deposit", requested=D(6000)), D(expected)
            )

    def test_conflict(self):
        with self.assertRaises(ValueError):
            eligible(D(10), (Reservation("X", D(2)), Reservation("X", D(3))))
