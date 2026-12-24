import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from packaging.version import Version

from tools.release import (
    check_ci,
    checked_assets,
    main,
    publish,
    release_notes,
    tag,
    target,
    verify_versions,
)


class TestRelease(unittest.TestCase):
    def test_bumps(self):
        for change, result in zip(
            ("major", "minor", "patch"), ("2.0.0", "1.3.0", "1.2.4"), strict=True
        ):
            self.assertEqual(target(Version("1.2.3"), change), Version(result))
        self.assertEqual(tag(target(Version("0.0.1"), "1.0.0-beta.1")), "v1.0.0-beta.1")
        for value in ["1.0", "01.0.0", "1.0.0-beta.01", "0.0.1", "1.0.0-final"]:
            with self.assertRaises(ValueError):
                target(Version("0.0.1"), value)

    def test_mismatch(self):
        wheel = "weft_mpesa-1.0.0b1-py3-none-any.whl"
        verify_versions(Version("1.0.0b1"), wheel, "1.0.0-beta.1")
        with self.assertRaises(SystemExit):
            verify_versions(Version("1.0.0b1"), wheel, "1.0.0")

    @patch("tools.release.run")
    def test_no_publication_without_consent(self, run):
        for version, approval in [("1.0.0", "abc"), ("1.0.0b1", "stale")]:
            with self.assertRaises(SystemExit):
                publish(Version(version), "abc", approval, None)
        run.assert_not_called()

    @patch("sys.argv", ["release.py", "--check-ci"])
    @patch("tools.release.check_ci")
    @patch("tools.release.run", side_effect=["", "abc"])
    def test_check_ci_does_not_publish(self, run, check):
        with patch("builtins.print"):
            main()
        check.assert_called_once_with("repos/garatropic/weft-mpesa-for-erpnext", "abc")
        self.assertEqual(run.call_count, 2)

    @patch("tools.release.run")
    def test_exact_commit_checks(self, run):
        checks = [
            dict(name=name, head_sha="abc", app=dict(slug="github-actions"), conclusion="success")
            for name in ("Lint", "ERPNext v15", "ERPNext v16", "Desk v16", "Desk v15")
        ]
        run.return_value = json.dumps([dict(check_runs=checks[:1]), dict(check_runs=checks[1:])])
        check_ci("repo", "abc")
        with self.assertRaises(SystemExit):
            check_ci("repo", "other")
        run.return_value = json.dumps([dict(check_runs=checks[:-1])])
        with self.assertRaises(SystemExit):
            check_ci("repo", "abc")
        checks[-1]["head_sha"] = "other"
        run.return_value = json.dumps([dict(check_runs=checks)])
        with self.assertRaises(SystemExit):
            check_ci("repo", "abc")
        checks[-1]["head_sha"] = "abc"
        checks[0]["conclusion"] = "failure"
        run.return_value = json.dumps([dict(check_runs=checks)])
        with self.assertRaises(SystemExit):
            check_ci("repo", "abc")

    @patch.object(Path, "read_text", return_value="## v1.0.0-beta.1\nFirst\n## v0.0.1\nOld")
    def test_changelog(self, read):
        self.assertEqual(release_notes("v1.0.0-beta.1"), "First")
        with self.assertRaises(SystemExit):
            release_notes("v1.0.0")

    @patch("sys.argv", ["release.py"])
    @patch("tools.release.run")
    def test_dirty_checkout_and_reused_tag(self, run):
        with patch("sys.stderr"):
            run.return_value = "dirty"
            with self.assertRaises(SystemExit):
                main()
            run.side_effect = ["", "existing"]
            with self.assertRaises(SystemExit):
                main()

    def test_changed_artifact_is_rejected(self):
        with TemporaryDirectory() as folder:
            out = Path(folder)
            (out / "source.zip").write_bytes(b"changed")
            (out / "manifest.json").write_text(
                json.dumps(
                    {
                        "revision": "abc",
                        "hashes": {"source.zip": hashlib.sha256(b"original").hexdigest()},
                    }
                )
            )
            with self.assertRaisesRegex(SystemExit, "changed"):
                checked_assets(out, "abc")

    @patch(
        "tools.release.checked_assets", return_value=["source.zip", "manifest.json", "notices.zip"]
    )
    @patch("tools.release.release_notes", return_value="Beta notes")
    @patch("tools.release.check_ci")
    @patch("tools.release.run")
    def test_private_prerelease_only(self, run, ci, notes, assets):
        run.side_effect = ["private", "abc", "", "0", "", ""]
        publish(Version("1.0.0b1"), "abc", "abc", Path("output"))
        self.assertIn("ref=refs/tags/v1.0.0-beta.1", run.call_args_list[-2].args)
        self.assertIn("--verify-tag", run.call_args.args)
        self.assertIn("--prerelease", run.call_args.args)
        run.side_effect = ["private", "abc", "", "1"]
        with self.assertRaisesRegex(SystemExit, "already exists"):
            publish(Version("1.0.0b1"), "abc", "abc", Path("output"))
        run.side_effect = ["public"]
        with self.assertRaisesRegex(SystemExit, "private"):
            publish(Version("1.0.0b1"), "abc", "abc", Path("output"))
