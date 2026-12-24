# Weft M-Pesa release notes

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
