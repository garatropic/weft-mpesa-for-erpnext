# Weft M-Pesa for ERPNext

Weft helps businesses that collect M-Pesa payments through a Paybill or Buy Goods Till answer two questions in ERPNext. **Did the money arrive? How much does the customer still owe?**

**Sandbox only** · Self-hosted ERPNext **v15 or v16** · Kenyan shillings (KES) · [GPL-3.0-only](LICENSE)

Live collections are disabled. Use a separate test site with sample data.

[Install a release](#installation) · [Guides](docs/README.md) · [API](docs/api/README.md) · [Release notes](CHANGELOG.md) · [Security](SECURITY.md)

## How does this help my ERPNext customer?

| What their team hears | What they can do in ERPNext |
| --- | --- |
| “I’ve already paid.” | The cashier can look up a verified receipt and apply it at checkout without asking the shopper to pay again. Two counters can’t use the same receipt. |
| “Can you send me a payment request?” | Staff can send a prompt to the customer’s phone (STK Push) from a Sales Invoice or [Sales Order](docs/product/order-advances.md) and check its status if the reply is delayed. |
| “Do we have to enter every payment by hand?” | Finance can let Weft create a Payment Entry when a verified payment matches an eligible invoice, or require approval first. |
| “Why don’t today’s totals match?” | Finance can import an M-Pesa statement, spot missing or conflicting receipts and follow a payment back to the sale. |
| “Did the bank receive the transfer?” | [Daily Reconciliation](docs/engineering/reconciliation.md#review-a-day) shows differences. Finance can [post settlements and charges](docs/product/settlements.md) and track bank allocations. |
| “Can we correct a payment?” | [Finance Operations](docs/product/finance-operations.md) links manual entries, reviews allocation changes and tracks [refunds and reversals](docs/product/refunds.md). |

## What happens when someone pays part of a bill?

A customer owes **KES 10,000** and pays **KES 6,000**. If you accept partial payments, the reference they enter determines where the money goes. **No payment plan is required.**

- **They use the invoice reference.** Once verified and posted, the payment reduces the invoice balance to **KES 4,000**.
- **They use their customer reference in Credit mode.** They have **KES 6,000 in credit**. The invoice stays open for KES 10,000 until finance applies the credit.

[Choose which reference to give customers](docs/product/payment-allocation.md)

## Can I use it with my own checkout?

Yes. Install Weft as a Frappe app. Your checkout can use the same payment checks as ERPNext’s point of sale. The [API guide](docs/api/README.md) covers authentication, receipt matching, approvals and safe retries. [OpenAPI](docs/api/openapi.json) · [Postman](docs/api/weft.postman_collection.json)

## Try it without Safaricom credentials

From the repository root, choose your ERPNext version and run its command with Docker Compose installed. Each creates a disposable ERPNext site, runs the tests and removes the site.

```sh
bash tests/smoke/run.sh v15
bash tests/smoke/run.sh v16
```

## Installation

Choose a tag from [GitHub Releases](https://github.com/garatropic/weft-mpesa-for-erpnext/releases). **If the beta is not listed yet**, use the disposable tests above. The example below requires access to the published prerelease.

Start in a Bench with matching Frappe and ERPNext major versions. Replace `weft.localhost` with your test site. For an existing installation, follow the [upgrade and recovery guide](docs/engineering/operations.md).

```sh
bench get-app --branch v1.0.0-beta.1 https://github.com/garatropic/weft-mpesa-for-erpnext.git
bench --site weft.localhost install-app weft_mpesa
bench --site weft.localhost migrate
bench --site weft.localhost list-apps
```

Check for `erpnext` and `weft_mpesa 1.0.0b1`. Python displays the beta number as `b1`. Stop if the version differs. For local development, run `bench start` and open your site on port 8000. Then [import a sample statement](docs/engineering/reconciliation.md#try-a-statement-import) or [connect a Safaricom sandbox account](docs/product/paybill-setup.md). A statement or callback alone cannot mark an invoice paid.

[All guides](docs/README.md) · [Contributing](docs/CONTRIBUTING.md) · [Release scope](docs/product/PRD.md#release-scope)
