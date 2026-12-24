# Weft guides

<img align="right" src="../weft_mpesa/public/images/weft-w.svg" alt="Weft" width="112">

Weft connects Safaricom M-Pesa (**Paybill** and **Buy Goods Till**) to native ERPNext accounting—covering POS checkout, STK Push, daily reconciliation, bank settlements, and finance approvals.

> **Beta 2.** New sites and upgrades default to sandbox. [Payment links, reports and production setup](engineering/v1.md) require separate configuration. Provider and finance acceptance are still outstanding.

## I’m evaluating Weft

- [Check supported versions and install the app](../README.md#installation)
- [Try a statement import without Safaricom credentials](engineering/reconciliation.md#try-a-statement-import)
- [Check which Safaricom services your Paybill or Till needs](product/daraja-accounts.md)
- [Build a checkout with the API](api/README.md) · [OpenAPI](api/openapi.json) · [Postman](api/weft.postman_collection.json)
- [Read release notes](../CHANGELOG.md) · [Report a security issue privately](../SECURITY.md)

## I’m setting up payments

- [Connect a Paybill or Till](product/paybill-setup.md)
- [Choose between paying an invoice and adding customer credit](product/payment-allocation.md)
- [Collect a Sales Order deposit](product/order-advances.md)
- [Give cashiers and reviewers access](api/README.md#setup) · [Check permissions by record](doctypes.md)
- [Set up approvals](engineering/posting.md#adopt-a-posting-workflow)
- [Upgrade, suspend processing or recover a site](engineering/operations.md)

## I need to check a payment

- [Take a payment at the counter](engineering/posting.md#take-a-payment-at-checkout)
- [Find a receipt](product/paybill-setup.md#find-a-payment-in-desk) or [check a phone prompt](engineering/posting.md#check-an-unanswered-stk-request)
- [Resolve a payment on hold](engineering/posting.md#resolve-exceptions)
- [Review a payment in Finance Operations](product/finance-operations.md)
- [Record a refund or external reversal](product/refunds.md)
- [Compare ERPNext with a statement](engineering/reconciliation.md) · [Record transfers and charges](product/settlements.md)

## I’m developing or releasing Weft

- [Test Weft locally](engineering/testing.md) · [Run local checks](engineering/README.md#foundation-checks)
- [Prepare a release](engineering/releases.md) · [Integrate confirmations and companion apps](api/extensions.md)
- [Contribute](CONTRIBUTING.md) · [Engineering handbook](engineering/README.md)
- [Test Safaricom callbacks](engineering/sandbox.md) · [Check POS and API coverage](api/acceptance.md)
- [Review product requirements](product/PRD.md) · [Check release cases](product/acceptance.md)
- [Restore a site safely](engineering/restore.md) · [Prepare source and notices](engineering/delivery.md)

---

[Garatropic](https://garatropic.com) · [README](../README.md)
