"""Run fast policies and provider contracts without loading Bench."""

import sys
import unittest
from importlib import import_module
from pathlib import Path


def suite(root: Path) -> unittest.TestSuite:
    tests = unittest.TestSuite()
    for package in ("policies", "daraja"):
        folder = root / "weft_mpesa" / package
        for path in folder.rglob("test_*.py"):
            raise SystemExit(f"Rename {path.name} to unit_*.py to keep it out of Bench")
        modules = sorted(folder.rglob("unit_*.py"))
        if not modules:
            raise SystemExit(f"No unit tests found in {package}")
        for path in modules:
            name = ".".join(path.relative_to(root).with_suffix("").parts)
            found = unittest.defaultTestLoader.loadTestsFromModule(import_module(name))
            if not found.countTestCases():
                raise SystemExit(f"No tests found in {name}")
            tests.addTests(found)
    return tests


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    result = unittest.TextTestRunner().run(suite(root))
    if "frappe" in sys.modules:
        raise SystemExit("Offline tests imported Frappe")
    raise SystemExit(not result.wasSuccessful() or bool(result.skipped))
