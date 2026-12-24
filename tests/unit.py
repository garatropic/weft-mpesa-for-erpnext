"""Discover fast policies and provider contracts without loading Bench."""

import unittest
from pathlib import Path


def suite(root: Path) -> unittest.TestSuite:
    tests = unittest.TestSuite()
    for package in ("policies", "daraja"):
        found = unittest.TestLoader().discover(
            str(root / "weft_mpesa" / package), pattern="unit_*.py", top_level_dir=str(root)
        )
        if not found.countTestCases():
            raise SystemExit(f"No unit tests found in {package}")
        tests.addTests(found)
    return tests


if __name__ == "__main__":
    result = unittest.TextTestRunner().run(suite(Path(__file__).resolve().parents[1]))
    raise SystemExit(not result.wasSuccessful())
