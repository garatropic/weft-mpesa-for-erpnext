# Weft guides

**Testing only.** Use a separate ERPNext site and invented customer details. Live payments are disabled.

## I’m evaluating Weft

- [Check supported versions and install the app](../README.md#installation)
- [Try a statement import without Safaricom credentials](engineering/reconciliation.md#try-a-statement-import)
- [Check which Safaricom services your Paybill or Till needs](product/daraja-accounts.md)
- [Build a checkout with the API](api/README.md) · [OpenAPI](api/openapi.json) · [Postman](api/weft.postman_collection.json)
- [Read release notes](../CHANGELOG.md) · [Report a security issue privately](../SECURITY.md)

## I’m setting up payments

- [Connect a Paybill or Till](product/paybill-setup.md)
- [Choose between paying an invoice and adding customer credit](product/payment-allocation.md)
- [Give cashiers and reviewers access](api/README.md#setup) · [Check permissions by record](doctypes.md)
- [Set up approvals](engineering/posting.md#adopt-a-posting-workflow)
- [Upgrade, suspend processing or recover a site](engineering/operations.md)

## I need to check a payment

- [Take a payment at the counter](engineering/posting.md#take-a-payment-at-checkout)
- [Find a receipt](product/paybill-setup.md#find-a-payment-in-desk) or [check a phone prompt](engineering/posting.md#check-an-unanswered-stk-request)
- [Resolve a payment on hold](engineering/posting.md#resolve-exceptions)
- [Compare ERPNext with a statement](engineering/reconciliation.md)

## I’m developing or releasing Weft

- [Prepare a release](engineering/releases.md) · [Integrate confirmations and companion apps](api/extensions.md)
- [Contribute](CONTRIBUTING.md) · [Run local checks](engineering/README.md#foundation-checks)
- [Test Safaricom callbacks](engineering/sandbox.md) · [Check POS and API coverage](api/acceptance.md)
- [Review product requirements](product/PRD.md) · [Check release cases](product/acceptance.md)
- [Restore a site safely](engineering/restore.md) · [Prepare source and notices](engineering/delivery.md)
