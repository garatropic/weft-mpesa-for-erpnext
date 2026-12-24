# Weft M-Pesa release notes

## Unreleased

Weft now uses [AGPL-3.0-only](LICENSE). The existing `v1.0.0-beta.1` and `v1.0.0-beta.2` tags remain GPLv3-only. Third-party components keep their own licenses.

## v1.0.0-beta.2

This prerelease supports self-hosted Frappe and ERPNext v15 and v16. Bench reports `1.0.0b2`. The payment API remains v1.

### What changed

- Share an expiring Payment Request link. Customers can pay in installments under company policy. Verified funds reduce the amount available for another prompt while posting is pending.
- A paid request stays paid. Companies can allow the same link to collect the remaining invoice balance separately.
- Manage multiple Paybills and Tills in M-Pesa Operations. Review changes before applying them and retry failed syncs independently.
- Explore five reports in M-Pesa Analytics. Schedule summaries with optional CSV or XLSX attachments under the recipient’s permissions.
- Follow payment updates in Desk and at checkout. Refunds check the funding wallet, recipient and approval before execution. Alternative recipients always require manual execution.

### Install or upgrade

[Install beta 2](README.md#installation) on a disposable site first. To upgrade from beta 1, [back up your site and record the current revisions](docs/engineering/operations.md), migrate, rebuild assets and restart Bench. Check pending requests, receipt history, balances and approvals. If verification fails, restore the matching code, database and files together.

### Before live use

Sandbox remains the default. Live collections and outbound refunds require [separate configuration and independent review](docs/engineering/v1.md). Provider validation, production load testing and finance sign-off remain outstanding. Use synthetic data for evaluation.

## v1.0.0-beta.1

**Sandbox only.** This first beta targets self-hosted ERPNext and Frappe v15 or v16. The Python package reports `1.0.0b1`. The payment API remains v1.

### What you can try

- Start with a Paybill or Buy Goods Till. Trace a reported payment through independent verification, approvals and posting.
- Send an invoice or order prompt, apply a receipt at checkout and reconcile a shift. A verified KES 6,000 payment posted to a KES 10,000 invoice leaves KES 4,000 outstanding.
- Review corrections, refunds and reversals. Outbound refunds and live collections remain disabled.
- Use [companion app hooks](docs/api/extensions.md) to restrict posting or add dimensions. Optional confirmations require approved contacts and installed delivery adapters. Check their status on Weft Posting.

### Installation and migration

[Install the tagged release](README.md#installation) on a disposable site first. Before upgrading a development installation, [back up the site and record the current revisions](docs/engineering/operations.md). Migration adds confirmation fields to Weft Posting. Existing posted receipts are not queued again. Review notification settings before enabling the scheduler.

If validation fails, stop workers and restore the matching code, database and files together. Reconcile pending receipts before retrying.

### Limits

Provider sandbox evidence, isolated site acceptance and finance sign-off are separate checks. Do not use this beta for live collections. Frappe Cloud and Marketplace availability are unverified.
