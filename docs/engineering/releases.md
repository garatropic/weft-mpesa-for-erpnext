# Prepare a Weft release

Use a clean checkout in a test Bench. Install the [development tools](README.md#foundation-checks), `packaging` and `flit_core` with Python 3.12. The release script reads `weft_mpesa/__init__.py`. The app version and the payment API version are independent.

## Choose a version

Follow [Semantic Versioning](https://semver.org/). Consider client contracts, accounting behavior and migration requirements together.

| Change | Example | From 1.2.3 |
| --- | --- | --- |
| Patch | Fix a replay bug without changing the API | 1.2.4 |
| Minor | Add an optional field with a backwards-compatible migration | 1.3.0 |
| Major | Remove a response field or require incompatible allocation rules | 2.0.0 |

Use an explicit version for a prerelease or promotion. Git tag `v1.0.0-beta.1` corresponds to Python `1.0.0b1`. The script also accepts numbered alpha and rc versions. A tag identifies one commit forever.

## Rehearse a change

From the app root, preview the next beta. Without a mode flag the command is read-only.

```sh
python tools/release.py
python tools/release.py --dry-run --next 1.0.0-beta.2
```

For a new release, replace `--dry-run` with `--prepare` to update the version only. For a regular bump use `--next patch`, `--next minor` or `--next major`. Update the installation example, smoke expectations and [changelog](../../CHANGELOG.md). Use a heading like `## v1.0.0-beta.2`. Review and commit these changes together.

## Verify the candidate

1. Run the [foundation and Bench checks](README.md#testing-and-review) on the exact revision. Run `python -m unittest discover -s tests`. Run `python tools/release.py --check-ci` from a clean checkout with GitHub CLI authenticated. It checks the current commit without creating a tag. Verify Lint, ERPNext v15, ERPNext v16, Desk v15 and Desk v16 on GitHub. Use the [test guide](testing.md) to reproduce failures. Check the new tag is unused locally and remotely.
2. In a disposable clone, tag the candidate locally. Use the tagged source for fresh installations and [upgrades](operations.md) on v15 and v16. Compare receipt IDs, pending approvals, retries, mappings, credentials, custom workflows and opening balances. Replaying a receipt must leave one Payment Entry.
3. For each test site, run the following with a new ignored output directory. Bench must be available on PATH.

```sh
python tools/release.py --verify --site weft.localhost --out .local/check-01
```

4. Complete the [source and notice review](delivery.md). Confirm the version, hashes, migration and rollback instructions. Review the actual files for private data. Record results outside Git.

## Publish an approved private beta

Obtain the owner's explicit approval for the full commit SHA. In the private repository, with GitHub CLI authenticated, use `--publish-approved-sha FULL_COMMIT_SHA` instead of `--verify` and a fresh output directory. This creates the tag and a GitHub prerelease using the version's changelog entry. It attaches the source archive, manifest and license notices. Never use this command for a stable release.

Check the resulting tag, downloaded hashes and clean installation on both versions. If interrupted, inspect GitHub for a tag, draft or partial upload before retrying. Stop on a mismatch. Never move a published tag. Record any correction in a new release.

## Rehearse the first beta migration

This repository starts at the first beta. The earlier development revision is not part of its history. For a fresh installation, use the [smoke checks](../../README.md#try-it-without-safaricom-credentials).

To rehearse an upgrade, use a separate checkout that already contains both revisions. Set `base` to the reviewed baseline commit. Confirm it reports `0.0.1` or `1.0.0b1` before running the Docker Compose checks.

```sh
: "${base:?Set base to the earlier development commit}"
git show "$base:weft_mpesa/__init__.py"
bash tests/upgrade/run.sh v15 "$base"
bash tests/upgrade/run.sh v16 "$base"
```

The runner uses an isolated database and the candidate dependencies. It restores the pre-upgrade backup on a separate synthetic site with the earlier app code. It checks an encrypted test credential, posted receipt, pending approval, retry marker and remaining balance. This complements the tagged install. For a later release, update the fixture and baseline together.
