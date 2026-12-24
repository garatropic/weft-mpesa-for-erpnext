"""Offline checks for the source handoff verifier."""

import tomllib
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from tools.check_delivery import REVIEWED_ASSETS, asset_inventory, inventory
from weft_mpesa.hooks import app_license


class TestDelivery(unittest.TestCase):
    def test_app_license_matches_package_and_frappe(self):
        project = tomllib.loads(Path("pyproject.toml").read_text())["project"]
        self.assertEqual(project["license"], "AGPL-3.0-only")
        self.assertEqual(app_license, project["license"])
        self.assertIn(
            "GNU AFFERO GENERAL PUBLIC LICENSE", Path("LICENSE").read_text().splitlines()[0]
        )

    def test_unreviewed_assets_block_handoff(self):
        with ZipFile(BytesIO(), "w") as archive:
            archive.writestr("weft_mpesa/desk.js", "const demo = true;")
            entry = asset_inventory(archive, "example")["weft_mpesa/desk.js"]
            self.assertEqual(entry["revision"], "example")
            self.assertEqual(entry["license"], "AGPL-3.0-only")
            archive.writestr("weft_mpesa/desk.woff", b"unreviewed")
            with self.assertRaises(SystemExit):
                asset_inventory(archive, "example")

    def test_reviewed_assets_match_the_shipped_bytes(self):
        with ZipFile(BytesIO(), "w") as archive:
            for name in REVIEWED_ASSETS:
                archive.write(name)
            self.assertEqual(set(asset_inventory(archive, "example")), set(REVIEWED_ASSETS))
        with ZipFile(BytesIO(), "w") as archive:
            archive.writestr("weft_mpesa/public/images/weft.png", b"changed")
            with self.assertRaises(SystemExit):
                asset_inventory(archive, "example")

    def test_notice_alone_is_not_a_license(self):
        from email.message import Message

        metadata = Message()
        metadata["License-Expression"] = "Apache-2.0"
        metadata["License-File"] = "NOTICE"
        package = SimpleNamespace(
            version="0.3.1", metadata=metadata, files=[Path("daraja.dist-info/licenses/NOTICE")]
        )
        with (
            TemporaryDirectory() as root,
            patch("tools.check_delivery.distribution", return_value=package),
            self.assertRaisesRegex(SystemExit, "Missing license"),
        ):
            inventory(Path(root), ["bytegigs-daraja==0.3.1"])
