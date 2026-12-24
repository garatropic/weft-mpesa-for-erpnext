# Weft M-Pesa for ERPNext

<img align="right" src="weft_mpesa/public/images/weft.png" alt="Weft" width="200">

**Accounting-grade Safaricom M-Pesa for ERPNext.** Connect Paybills and Buy Goods Tills to native ERPNext ledgers—from POS counters and STK Push prompts to daily reconciliation, bank settlements, and finance approvals.

Built by [Garatropic](https://garatropic.com) · Self-hosted ERPNext **v15 & v16** · Python **>= 3.11** · Kenyan shillings (KES) · [GPL-3.0-only](LICENSE)

> **V1 development build.** New sites and upgrades default to sandbox. [Payment links, reports and production setup](docs/engineering/v1.md) require separate configuration. Provider and finance acceptance are still outstanding.

[Why Weft?](#why-weft) · [Capabilities](#what-it-covers-in-erpnext) · [Configurable Rules](#configurable-payment-rules) · [API & Extensions](#integrate-with-your-checkout-or-companion-app) · [Try It](#try-it-in-minutes-without-safaricom-credentials) · [Install](#installation) · [Guides](docs/README.md)

## Why Weft?

Most M-Pesa integrations trust a single webhook, double-post on retries, or leave finance teams reconciling spreadsheets by hand. Weft is built for real accounting teams and the developers who support them:

- **No unverified posting** — Every payment moves through three distinct stages: **Reported → Independently Verified → Posted**. A callback, STK acknowledgment, or CSV import alone never marks an invoice paid.
- **100% native ERPNext accounting** — Creates standard ERPNext **Payment Entries**, POS payment rows, Internal Transfers, and Journal Entries. No shadow ledger; works seamlessly with ERPNext Bank Reconciliation and Payment Reconciliation.
- **Safe under concurrency and retries** — Idempotency keys, database locks, and reservation ownership stop two POS counters from claiming the same receipt and ensure duplicate callbacks produce one ledger outcome.
- **Built for both counters and finance** — Cashiers claim verified receipts at POS; sales teams trigger STK Push from Sales Invoices and Sales Orders; finance closes the day in **Daily Reconciliation** and **Finance Operations**.
- **Configurable, not hardcoded** — Control partial payments, customer credit vs. FIFO, overpayments, and single/maker-checker/multi-stage approvals per company or per M-Pesa account.
- **API-first and extensible** — Power your own web or mobile checkout with the same idempotent v1 HTTP API that drives ERPNext POS, or extend posting with companion app hooks.

## What it covers in ERPNext

| Area | What Weft does |
| --- | --- |
| **Point of Sale (POS)** | Cashiers search, reserve, and apply verified M-Pesa receipts to native POS payment rows. Two counters cannot claim the same receipt. |
| **STK Push** | Staff send phone payment prompts from a Sales Invoice, [Sales Order](docs/product/order-advances.md), or POS draft and query delayed status. |
| **Native posting** | Creates native ERPNext **Payment Entries** (after verification or after approval) and links them back to the verified receipt. |
| **Reconciliation** | Imports M-Pesa CSV statements or syncs Daraja Pull Transactions, flags missing or conflicting receipts, and feeds [Daily Reconciliation](docs/engineering/reconciliation.md#review-a-day). |
| **Settlements & fees** | Posts approved M-Pesa-to-bank transfers (Internal Transfer Payment Entry) and M-Pesa fee Journal Entries, and tracks [bank allocations](docs/product/settlements.md). |
| **Finance operations** | Links manual entries, previews and applies invoice reallocations, and tracks [refunds and external reversals](docs/product/refunds.md) in [Finance Operations](docs/product/finance-operations.md). |

## Configurable payment rules

Configure rules per company in **Weft Company Settings** and override them per **Weft M-Pesa Account**:

| Setting | Options (default first) |
| --- | --- |
| **Channels** | C2B (`Enabled` / `Disabled`), STK Push (`Enabled` / `Disabled`) |
| **Partial payments** | `Accept` or `Reject` — no payment plan is required |
| **Customer references** | `Disabled`, `Credit`, or `FIFO` (`Posting date` / `Due date`) |
| **Overpayments** | `Credit` or `Reject` |
| **New payment on a settled invoice** | `Reject` or `Advance` |
| **Posting** | `After verification` or `Review first` |
| **Approval workflow** | `Maker-checker`, `Single approver`, `Multi-stage`, or `Custom workflow` |

For worked examples of invoice vs. customer references (such as a KES 6,000 partial payment against a KES 10,000 invoice), see [payment allocation](docs/product/payment-allocation.md).

## Integrate with your checkout or companion app

- **HTTP API v1** — Call `/api/method/weft_mpesa.api.v1.*` with Frappe token auth (`Authorization: token key:secret`) or a Desk session. Scope each user or integration with **Weft Payment Access** and pass an `idempotency_key` (or `key`) on every POST for safe retries. Explore the [API guide](docs/api/README.md), [OpenAPI spec](docs/api/openapi.json), and [Postman collection](docs/api/weft.postman_collection.json), or test calls directly in Desk via **Weft Company Settings → Developer → API explorer**.
- **Companion app hooks** — Attach `weft_payment_rules` hooks to narrow posting dimensions (Cost Center / Project) or plug in customer confirmation delivery adapters. See [extensions and confirmations](docs/api/extensions.md).
- **Daraja requirements** — Check which Safaricom services a Paybill or Buy Goods Till needs in the [Daraja account matrix](docs/product/daraja-accounts.md).

## Try it in minutes without Safaricom credentials

From the repository root, run the 116 offline policy and Daraja adapter tests in under a second:

```sh
python tests/unit.py
```

To spin up a disposable ERPNext site, run migrations, execute the full app suite, and tear down cleanly (requires Docker Compose), choose your ERPNext version:

```sh
bash tests/smoke/run.sh v15
bash tests/smoke/run.sh v16
```

To run the six Playwright Desk journeys or inspect CI coverage, see the [local test guide](docs/engineering/testing.md).

## Installation

Choose a tag from [GitHub Releases](https://github.com/garatropic/weft-mpesa-for-erpnext/releases). **If the beta is not listed yet**, use the disposable test runners above.

Start in a Bench with matching Frappe and ERPNext major versions. Replace `weft.localhost` with your test site. For an existing installation, follow the [upgrade and recovery guide](docs/engineering/operations.md).

```sh
bench get-app --branch v1.0.0-beta.1 https://github.com/garatropic/weft-mpesa-for-erpnext.git
bench --site weft.localhost install-app weft_mpesa
bench --site weft.localhost migrate
bench --site weft.localhost list-apps
```

Confirm `erpnext` and `weft_mpesa 1.0.0b1` appear in the output. For local development, run `bench start` and open your site on port 8000. Next, [import a sample statement](docs/engineering/reconciliation.md#try-a-statement-import) or [connect a Safaricom sandbox account](docs/product/paybill-setup.md).

## Contributing

Issues and pull requests are welcome. Start with an [open issue](https://github.com/garatropic/weft-mpesa-for-erpnext/issues) or read the [contributing guide](docs/CONTRIBUTING.md) for local checks and pull request guidelines.

---

[Garatropic](https://garatropic.com) · [All guides](docs/README.md) · [DocTypes](docs/doctypes.md) · [Engineering handbook](docs/engineering/README.md) · [Release notes](CHANGELOG.md) · [Security](SECURITY.md) · [Release scope](docs/product/PRD.md#release-scope)
