# Contributing to Weft

Weft is a Frappe app for self-hosted ERPNext v15 and v16. Contributions can include clearer instructions, reproducible bug reports, tests or code.

Contribute only material you have the right to share under [AGPL-3.0-only](../LICENSE). Identify third-party material and preserve its license and notices.

## Start with an issue

1. Find an [open issue](https://github.com/garatropic/weft-mpesa-for-erpnext/issues) in the relevant [milestone](https://github.com/garatropic/weft-mpesa-for-erpnext/milestones). Check its prerequisites and open blockers.
2. Read its acceptance criteria alongside the [product requirements](product/PRD.md) and [acceptance cases](product/acceptance.md). Flag any disagreement before changing payment behavior.
3. Start a focused branch from current `main`. Keep the change small enough for someone else to review and reproduce.

For a bug report, include the ERPNext and Frappe versions, role, steps, expected result and actual result. Use invented data. For example, show how importing the [sample CSV](engineering/reconciliation.md#try-a-statement-import) twice changed the row counts.

## Protect payment data

- Use synthetic data in code, tests, screenshots, logs, issues and pull requests. Leave out real receipts, phone numbers, credentials, private URLs, backups and local plans.
- Use a fresh test site for [sandbox testing](engineering/sandbox.md). Keep live collections disabled. Block outbound access **before starting** a [restored site](engineering/restore.md).
- Keep development files under ignored `.local/`. Check the staged diff for sensitive information before committing.

## Make the change

For development, use the disposable smoke sites or a dedicated Bench with a local checkout of your branch. Keep [release installations](../README.md#installation) separate. Follow the [engineering handbook](engineering/README.md) for local tools and coding standards. Report vulnerabilities [privately](../SECURITY.md).

- Keep payment rules in focused, testable functions. Separate provider calls from ERPNext accounting writes.
- Check permissions, company scope and approvals on the server. When changing a DocType, update the [DocType reference](doctypes.md) and test both allowed and denied actions.
- Preserve original evidence. Verify receipts independently before posting. Use ERPNext Payment Entries for invoices and native payment rows for checkout. Make retries safe.
- Use native Desk controls. Update the relevant [user guide](README.md) when a task, label or permission changes.

## Write a useful guide

Start with a task the reader recognizes, such as “Find a missing payment.” Use the labels they see in Desk. Show the expected result and what to check if it differs. Follow the [writing guidelines](../AGENTS.md#write-for-people).

## Check your work

Start with `python tests/unit.py` after installing the development dependencies. The [test guide](engineering/testing.md) covers local discovery, browser setup and CI.

| Change | What to verify |
| --- | --- |
| Documentation | Open links, check Desk labels and try changed examples with synthetic data. |
| Python or provider logic | Run the [foundation checks](engineering/README.md#foundation-checks) and focused tests. Run the pinned Frappe Semgrep rules on changed app logic. Simulate provider responses. |
| Payment behavior | Run the app suite on a disposable site. Check balances, credit, ledger entries, duplicate delivery, permissions and rollback as applicable. |
| Desk flow | Try the task as the affected user, including restricted access and recovery from errors. Share only sanitized observations. |
| Packaging, hooks, migrations or version-sensitive integration | Run both Docker smoke checks below. Verify upgrades preserve existing settings and workflows. |
| Dependencies or shipped assets | Update the inventory and follow the [source delivery checklist](engineering/delivery.md) before distribution. |

From a configured Bench directory, replace `weft.localhost` with your disposable test site.

```sh
bench --site weft.localhost run-tests --app weft_mpesa
```

From the repository root with Docker Compose running, use these commands for both supported versions.

```sh
bash tests/smoke/run.sh v15
bash tests/smoke/run.sh v16
```

## Open a pull request

Use focused [Conventional Commits](https://www.conventionalcommits.org/). A documentation change could use `docs: explain statement import results`.

- Link the issue and explain what changed for the user.
- Map each acceptance criterion to a test or sanitized observation. Include the versions and roles checked.
- Identify any unverified behavior, including simulated provider results. Keep the issue open while required checks or criteria remain unresolved.
- Call out changes to permissions, migration steps, dependencies or accounting outcomes so reviewers know what to verify.

[Documentation home](README.md) · [Engineering handbook](engineering/README.md)
