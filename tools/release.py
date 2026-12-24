"""Prepare, verify and (only with explicit approval) publish a private beta."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from packaging.utils import parse_wheel_filename
from packaging.version import Version

SOURCE = Path("weft_mpesa/__init__.py")
REPO = "garatropic/weft-mpesa-for-erpnext"
LABELS = {"a": "alpha", "b": "beta", "rc": "rc"}


def tag(version: Version) -> str:
    if (
        len(version.release) != 3
        or version.epoch
        or version.local
        or version.is_postrelease
        or version.is_devrelease
    ):
        raise ValueError("Expected a three-part release or numbered prerelease")
    suffix = ""
    if version.pre:
        kind, number = version.pre
        suffix = f"-{LABELS[kind]}.{number}"
    return f"v{version.base_version}{suffix}"


def target(current: Version, change: str) -> Version:
    tag(current)
    if change in ("major", "minor", "patch"):
        parts = list(current.release)
        index = ("major", "minor", "patch").index(change)
        parts[index] += 1
        parts[index + 1 :] = [0] * (2 - index)
        return Version(".".join(map(str, parts)))
    match = re.fullmatch(
        r"v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-(alpha|beta|rc)\.(0|[1-9]\d*))?",
        change,
        re.ASCII,
    )
    if not match:
        raise ValueError("Use major, minor, patch or a SemVer release such as 1.0.0-beta.1")
    result = Version(change)
    if result <= current:
        raise ValueError("Version must increase")
    return result


def run(*command):
    return subprocess.check_output(command, text=True).strip()


def verify_versions(version, wheel, installed):
    name, built, _, _ = parse_wheel_filename(wheel)
    if name != "weft-mpesa" or built != version or Version(installed) != version:
        raise SystemExit("Wheel, Bench and source versions must match")


def verify_candidate(version, site, out):
    subprocess.run([sys.executable, "tools/check_delivery.py", str(out)], check=True)
    manifest = json.loads((out / "manifest.json").read_text())
    apps = run("bench", "--site", site, "list-apps", "--format", "text")
    installed = re.search(r"^weft_mpesa\s+(\S+)", apps, re.M)
    if not installed:
        raise SystemExit("Missing Weft installation")
    verify_versions(version, manifest["verified_wheel"], installed[1])
    return manifest["revision"]


def check_ci(remote, revision):
    pages = json.loads(
        run(
            "gh",
            "api",
            "--paginate",
            "--slurp",
            f"{remote}/commits/{revision}/check-runs?per_page=100",
        )
    )
    checks = [check for page in pages for check in page["check_runs"]]
    passed = {
        c["name"]
        for c in checks
        if c["conclusion"] == "success"
        and c["app"]["slug"] == "github-actions"
        and c["head_sha"] == revision
    }
    required = {"ERPNext v15", "ERPNext v16", "Lint", "Desk v15", "Desk v16"}
    if not required <= passed or any(c["conclusion"] != "success" for c in checks):
        raise SystemExit("Missing or failing checks on this commit")


def release_notes(title):
    sections = re.split(r"^## ", Path("CHANGELOG.md").read_text(), flags=re.M)
    bodies = [
        section.partition("\n")[2].strip()
        for section in sections
        if section.startswith(title + "\n")
    ]
    if len(bodies) != 1 or not bodies[0]:
        raise SystemExit("Missing or duplicate release notes")
    return re.sub(
        r"\]\(((?:docs/|README\.md)[^)]*)\)",
        rf"](https://github.com/{REPO}/blob/{title}/\1)",
        bodies[0],
    )


def checked_assets(out, revision):
    manifest = json.loads((out / "manifest.json").read_text())
    if manifest["revision"] != revision or "source.zip" not in manifest["hashes"]:
        raise SystemExit("Invalid source manifest")
    bundle = out / "notices.zip"
    with ZipFile(bundle, "x", ZIP_DEFLATED) as archive:
        for name, digest in manifest["hashes"].items():
            path = out / name
            if (
                not path.resolve().is_relative_to(out.resolve())
                or hashlib.sha256(path.read_bytes()).hexdigest() != digest
            ):
                raise SystemExit("Delivery file changed after build")
            if name.startswith("notices/") or name == "LICENSE":
                archive.write(path, name)
    return [str(out / name) for name in ("source.zip", "manifest.json", "notices.zip")]


def publish(version, revision, approval, out):
    if revision != approval or version.pre is None or version.pre[0] != "b":
        raise SystemExit("Only an explicitly approved beta commit can be published")
    remote = f"repos/{REPO}"
    if run("gh", "api", remote, "--jq", ".visibility") != "private":
        raise SystemExit("Expected a private repository")
    check_ci(remote, revision)
    title = tag(version)
    if run("git", "rev-parse", "HEAD") != revision or run("git", "status", "--porcelain"):
        raise SystemExit("Candidate changed after verification")
    body = release_notes(title)
    if run("gh", "api", f"{remote}/git/matching-refs/tags/{title}", "--jq", "length") != "0":
        raise SystemExit("Remote tag already exists")
    assets = checked_assets(out, revision)
    # Creating a ref fails atomically if another maintainer took this tag.
    run("gh", "api", f"{remote}/git/refs", "-f", f"ref=refs/tags/{title}", "-f", f"sha={revision}")
    run(
        "gh",
        "release",
        "create",
        title,
        "--repo",
        REPO,
        "--verify-tag",
        "--prerelease",
        "--title",
        title,
        "--notes",
        body,
        *assets,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--next", help="major, minor, patch or explicit SemVer")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="preview only (default)")
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument(
        "--check-ci", action="store_true", help="Check this commit on GitHub without publishing"
    )
    mode.add_argument("--publish-approved-sha")
    parser.add_argument("--site")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if run("git", "status", "--porcelain"):
        parser.error("Use a clean checkout")
    if args.check_ci:
        if args.next or args.site or args.out:
            parser.error("--check-ci checks only the current commit")
        revision = run("git", "rev-parse", "HEAD")
        check_ci(f"repos/{REPO}", revision)
        print(f"CI passed for {revision}")
        return
    current = Version(re.fullmatch(r'__version__ = "([^"]+)"\s*', SOURCE.read_text())[1])
    try:
        version = target(current, args.next) if args.next else current
        tag(version)
    except ValueError as error:
        parser.error(str(error))
    if run("git", "tag", "--list", tag(version)):
        parser.error("Local tag already exists")
    print(tag(version), version, run("git", "rev-parse", "HEAD"))
    if args.prepare:
        if not args.next:
            parser.error("Supply --next")
        SOURCE.write_text(f'__version__ = "{version}"\n')
    elif args.verify or args.publish_approved_sha:
        if args.next or not args.site or not args.out:
            parser.error("Verify the current version with --site and a fresh --out")
        revision = verify_candidate(version, args.site, args.out)
        if args.publish_approved_sha:
            publish(version, revision, args.publish_approved_sha, args.out)


if __name__ == "__main__":
    main()
