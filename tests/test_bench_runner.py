"""Check the Bench exit-code workaround without installing a site."""

import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

RUNNER = Path(__file__).parent / "smoke/test-app.sh"


class TestBenchRunner(unittest.TestCase):
    def test_requires_exit_status_and_complete_success_summary(self):
        summary = "Ran 2 tests in 1s\nOK"
        cases = [
            (0, summary, True),
            (0, summary + " (skipped=1)", True),
            (1, summary, False),
            (0, "Ran 0 tests in 1s\nOK", False),
            (0, "Ran 2 tests in 1s", False),
            (0, "FAILED (errors=1)\n" + summary, False),
        ]
        with TemporaryDirectory() as directory:
            bench = Path(directory) / "bench"
            bench.write_text('#!/bin/sh\necho "$SUMMARY" >&2\nexit "$STATUS"\n')
            bench.chmod(0o700)
            for status, output, expected in cases:
                with self.subTest(status=status, output=output):
                    env = dict(os.environ, STATUS=str(status), SUMMARY=output)
                    env["PATH"] = directory + os.pathsep + env["PATH"]
                    run = subprocess.run(
                        ["bash", str(RUNNER), "synthetic.localhost"], env=env, capture_output=True
                    )
                    self.assertEqual(run.returncode == 0, expected, run.stderr)
