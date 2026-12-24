# Weft M-Pesa for ERPNext

<img align="right" src="weft_mpesa/public/images/weft-w.svg" alt="Weft" width="112">

Accept M-Pesa payments through a Safaricom Paybill or Buy Goods Till and see which sales and invoices they cover in ERPNext. Cashiers can check a receipt at the counter, sales teams can send a payment link, and finance teams can match the day’s payments to an M-Pesa statement.

Weft supports Kenyan shillings (KES) on self-hosted ERPNext **v15 and v16**.

> **Beta 2 is for evaluation.** Use sample data on a separate test site. New installations and upgrades default to sandbox. Live collections and outbound refunds require [separate setup and approval](docs/engineering/v1.md#review-production-capabilities-separately). Provider validation and finance sign-off are still pending.

## What it covers in ERPNext

| I want to… | Where to start |
| --- | --- |
| Take payment at the counter | Choose **M-Pesa** on the draft sale. Enter the customer’s receipt code and choose **Use payment**, or choose **Send STK Push** to send a prompt to their phone. [Checkout guide](docs/engineering/posting.md#take-a-payment-at-checkout) |
| Collect a deposit | Share a private link from a **Payment Request** for an invoice, or [take an advance on a Sales Order](docs/product/order-advances.md). [Payment link guide](docs/engineering/v1.md#collect-an-invoice-deposit) |
| Find a missing payment | Open **Weft M-Pesa Account → Transactions** and search for the receipt code. If the customer received a prompt but has no receipt, [check the request](docs/engineering/posting.md#check-an-unanswered-stk-request) before asking them to pay again. |
| Close the day | Compare receipts with the statement in [Daily Reconciliation](docs/engineering/reconciliation.md#review-a-day). Review unmatched payments, then [record bank transfers and fees](docs/product/settlements.md). |
| Correct a payment | Use [Finance Operations](docs/product/finance-operations.md) to review where the money went, preview a correction or [handle a refund](docs/product/refunds.md). |
| Review several Paybills or Tills | Open **M-Pesa Operations** to find unresolved payments. Use **M-Pesa Analytics** to [review reports by account or branch](docs/engineering/v1.md#review-multiple-accounts). |

## Has the customer paid?

A customer receives a link for a **KES 6,000 deposit** on a **KES 10,000 invoice**. Your company allows partial payments, so they pay **KES 2,000**. They don’t need a payment plan.

| Payment status | What you’ll see |
| --- | --- |
| **Reported** | Weft has received a payment report. The invoice still shows KES 10,000 outstanding. Wait for verification. |
| **Verified** | Independent evidence confirms the KES 2,000 payment. The customer can pay up to KES 4,000 more through the link while the first payment awaits posting. |
| **Posted** | ERPNext has recorded the KES 2,000 payment. The invoice now shows KES 8,000 outstanding. |

When the full deposit posts, ERPNext marks the **Payment Request** as paid. The customer still owes **KES 4,000** on the invoice. Your company decides whether the same link can collect that balance. [See how payment rules work](docs/product/payment-allocation.md).

## Try Weft with your team

1. Ask your ERPNext administrator to [install Weft](#installation) on a test site, [save a test account](docs/product/paybill-setup.md#1-prepare-the-company) and [give your team access](docs/api/README.md#setup).
2. As an **Accounts Manager**, [import a sample statement](docs/engineering/reconciliation.md#try-a-statement-import) without Safaricom credentials. Look for receipt `SAMPLE001` in **Transactions**. It should show **Reported**, with no change to the ledger.
3. Import the same file again. Weft should skip both rows. When you’re ready to try phone prompts, [connect a sandbox Paybill or Till](docs/product/paybill-setup.md).

## Installation

<details>
<summary>For ERPNext administrators — install Beta 2 on a test site</summary>

Use matching Frappe and ERPNext versions on a self-hosted Bench. Replace `weft.localhost` with your test site. If Weft is already installed, follow the [upgrade and recovery guide](docs/engineering/operations.md).

```sh
bench get-app --branch v1.0.0-beta.2 https://github.com/garatropic/weft-mpesa-for-erpnext.git
bench --site weft.localhost install-app weft_mpesa
bench --site weft.localhost migrate
bench --site weft.localhost list-apps
```

Confirm that `erpnext` and `weft_mpesa 1.0.0b2` appear in the list.

</details>

---

## License

Weft on `main` uses [AGPL-3.0-only](LICENSE). The published Beta 1 and Beta 2 releases retain their original GPLv3-only licenses.

If you modify this version and let people use it over a network, you must prominently offer those users free access to the corresponding source for the version they use. See the [hosting and distribution guide](docs/engineering/delivery.md#hosting-a-modified-version).

[All guides](docs/README.md) · [Release notes](CHANGELOG.md) · [API guide](docs/api/README.md) · [Security](SECURITY.md) · [Garatropic](https://garatropic.com)
