import unittest

from .workflow import CHECK, DENIED, DONE, START, required_stages, template, valid_steps


class ApprovalTests(unittest.TestCase):
    def test_direct_approval_cannot_satisfy_two_stages(self):
        self.assertFalse(required_stages(template(False), 2))

    def test_independent_review(self):
        steps = template(True)
        self.assertTrue(valid_steps(steps))
        self.assertTrue(required_stages(steps, 2))

    def test_optional_stage_does_not_enforce_three_reviews(self):
        steps = template(True) + [
            dict(state=CHECK, next_state="Second review"),
            dict(state="Second review", next_state=DONE),
        ]
        self.assertFalse(required_stages(steps, 3))

    def test_unfinished_path(self):
        self.assertFalse(valid_steps(template(True)[:1]))

    def test_conflicting_action_targets(self):
        steps = template(True)
        self.assertFalse(valid_steps(steps + [dict(steps[1], next_state=DENIED)]))

    def test_unreachable_stage(self):
        self.assertFalse(
            valid_steps(template(True) + [dict(state="Hidden", action="Pay", next_state=DONE)])
        )

    def test_terminal_state_must_not_reopen(self):
        self.assertFalse(
            valid_steps(template(True) + [dict(state=DENIED, action="Retry", next_state=CHECK)])
        )

    def test_cannot_bypass_independent_reviewer(self):
        self.assertFalse(
            valid_steps(template(True) + [dict(state=START, action="Pay", next_state=DONE)])
        )
