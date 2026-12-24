"""Rehearse an app-only source handoff from a clean, committed revision."""

import hashlib
import json
import subprocess
import sys
import tomllib
from importlib.metadata import distribution
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from packaging.requirements import Requirement

APP_LICENSE = "AGPL-3.0-only"

LICENSES = {
    "bytegigs-daraja": "Apache-2.0",
    "httpx": "BSD-3-Clause",
    "httpcore": "BSD-3-Clause",
    "h11": "MIT",
    "certifi": "MPL-2.0",
    "anyio": "MIT",
    "idna": "BSD-3-Clause",
    "typing-extensions": "PSF-2.0",
}


def git(*args):
    return subprocess.check_output(["git", *args]).strip()


def inventory(out, requirements):
    packages = {}
    while requirements:
        req = Requirement(requirements.pop())
        if req.marker and not req.marker.evaluate():
            continue
        name = req.name.lower().replace("_", "-")
        dist = distribution(name)
        license_id = dist.metadata.get("License-Expression") or dist.metadata.get("License")
        if dist.version not in req.specifier or license_id != LICENSES.get(name) or not license_id:
            raise SystemExit(f"Review dependency or license for {name} {dist.version}")
        if name in packages:
            continue
        files = [f for f in dist.files or [] if ".dist-info/licenses/" in str(f)]
        required = set(dist.metadata.get_all("License-File") or [])
        if name == "bytegigs-daraja":
            required.update(("LICENSE", "NOTICE"))
        if not required or not required.issubset(
            {str(f).split(".dist-info/licenses/", 1)[1] for f in files}
        ):
            raise SystemExit(f"Missing license or notice for {name}")
        notices = out / "notices" / name
        notices.mkdir(parents=True)
        for file in files:
            relative = PurePosixPath(str(file).split(".dist-info/licenses/", 1)[1])
            content = file.locate().read_bytes()
            if relative.is_absolute() or ".." in relative.parts or not content.strip():
                raise SystemExit(f"Invalid license or notice for {name}")
            target = notices / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        packages[name] = dict(
            version=dist.version,
            license=license_id,
            origin=f"https://pypi.org/project/{name}/{dist.version}/",
        )
        requirements.extend(dist.requires or [])
    return packages


def app_files(archive):
    return {
        name
        for name in archive.namelist()
        if name.startswith("weft_mpesa/") and not name.endswith("/")
    }


# Re-review the Weft payment template and artwork when their contents change.
REVIEWED_ASSETS = {
    "weft_mpesa/public/images/weft-icon.png": "f0287ddcd30657e7f306e2b826802bc80bc878784723935c45644d9cf4dda854",
    "weft_mpesa/public/images/weft-w-64.png": "f7eea327bdd50993098aa38975cf9c0c9f0215c3fbfa5e957d524d6f17f98b07",
    "weft_mpesa/public/images/weft-w.svg": "42ddd3266611037dae01ada3f6ff326ed59877bfc6d69a026034c024b584ffaa",
    "weft_mpesa/public/images/weft.png": "c86a2a55ff68e2af104e81016112939693c8e0fef1d7cd397aba490d38c78f9a",
    "weft_mpesa/www/weft_pay.html": "537ef950ae12c91f24000d404247d4ab35edbdfa2e5f76b4df5b2e1bbda10973",
}


def asset_inventory(archive, revision):
    """Include authored scripts and the reviewed payment page and brand files."""
    assets = {}
    for name in sorted(app_files(archive)):
        if name.endswith((".py", ".json")) or name in (
            "weft_mpesa/modules.txt",
            "weft_mpesa/patches.txt",
        ):
            continue
        checksum = hashlib.sha256(archive.read(name)).hexdigest()
        if not name.endswith(".js") and REVIEWED_ASSETS.get(name) != checksum:
            raise SystemExit(f"Review new asset type and license for {name}")
        assets[name] = dict(
            revision=revision,
            license=APP_LICENSE,
            notice="LICENSE",
            sha256=checksum,
        )
    return assets


def verify_build(source):
    """Build the archived revision offline and compare all app files and license bytes."""
    with TemporaryDirectory() as workspace, ZipFile(source) as archive:
        archive.extractall(workspace)
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--no-build-isolation",
                "--no-index",
                ".",
            ],
            cwd=workspace,
            check=True,
        )
        (wheel,) = Path(workspace).glob("weft_mpesa-*.whl")
        with ZipFile(wheel) as built:
            if app_files(built) != app_files(archive):
                raise SystemExit("Wheel and source app file lists differ")
            for item in app_files(archive):
                if built.read(item) != archive.read(item):
                    raise SystemExit(f"Wheel differs from source at {item}")
            (license_path,) = [
                item for item in built.namelist() if item.endswith(".dist-info/licenses/LICENSE")
            ]
            if built.read(license_path) != archive.read("LICENSE"):
                raise SystemExit("License mismatch")
        return wheel.name


def main():
    if git("status", "--porcelain"):
        raise SystemExit("Use a clean checkout of the exact revision.")
    revision = git("rev-parse", "HEAD").decode()
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=False)
    source = out / "source.zip"
    paths = [
        ".dockerignore",
        "weft_mpesa",
        "LICENSE",
        "README.md",
        "pyproject.toml",
        "docs",
        "CHANGELOG.md",
        "SECURITY.md",
        "tools/release.py",
        "tests/test_release.py",
        "tools/check_delivery.py",
        "tests/smoke",
        "tests/upgrade",
        "tests/restore",
        "tests/test_delivery.py",
    ]
    subprocess.run(
        ["git", "archive", "--format=zip", f"--output={source}", revision, "--", *paths], check=True
    )
    with ZipFile(source) as archive:
        assets = asset_inventory(archive, revision)
        for path in ["LICENSE", "README.md", "docs/engineering/delivery.md", "pyproject.toml"]:
            (out / Path(path).name).write_bytes(archive.read(path))

    project = tomllib.loads((out / "pyproject.toml").read_text())["project"]
    if project["license"] != APP_LICENSE:
        raise SystemExit("Review the changed application license")
    packages = inventory(out, project["dependencies"].copy())
    manifest = dict(
        revision=revision,
        verified_wheel=verify_build(source),
        license=project["license"],
        assets=assets,
        dependencies=packages,
        hashes={
            str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out.rglob("*"))
            if p.is_file()
        },
    )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"Checked {revision}. Review source, notices and actual shipping contents before distribution."
    )


if __name__ == "__main__":
    main()
