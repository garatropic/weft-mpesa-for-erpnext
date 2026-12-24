import unittest

from .dimensions import valid_dimensions


class DimensionTests(unittest.TestCase):
    def test_no_override(self):
        self.assertTrue(valid_dimensions({}, {}))

    def test_reject_non_mapping(self):
        self.assertFalse(valid_dimensions(None, {}))

    def test_amount_is_immutable(self):
        self.assertFalse(valid_dimensions({"paid_amount": "0"}, {}))

    def test_company_is_immutable(self):
        self.assertFalse(valid_dimensions({"company": "Other"}, {}))

    def test_empty_dimension(self):
        self.assertFalse(valid_dimensions({"project": ""}, {}))

    def test_dimension_requires_a_name(self):
        self.assertFalse(valid_dimensions({"cost_center": 1}, {}))

    def test_repeated_assignment(self):
        self.assertTrue(valid_dimensions({"project": "A"}, {"project": "A"}))

    def test_conflicting_assignments(self):
        self.assertFalse(valid_dimensions({"project": "A"}, {"project": "B"}))
