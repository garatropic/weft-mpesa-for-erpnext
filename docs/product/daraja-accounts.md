# Which Safaricom services do I need?

Use [Daraja](https://developer.safaricom.co.ke/), Safaricom’s developer portal, to check what’s enabled for your test account.

- **Customers pay directly** — Use customer-to-business (C2B) confirmation. Ask for external validation if you need to reject an invalid reference before payment.
- **You send a phone prompt** — Use M-PESA Express (STK Push). Express Query checks a prompt you already sent.
- **You need to find a payment** — Use Transaction Status for a receipt or Pull Transactions to compare recent activity.

Save the number customers pay in **Weft M-Pesa Account**. It becomes permanent. A Till can have a separate number for sending prompts. Confirm both numbers with Safaricom.

## Availability and verification

| Daraja product | Paybill | Till (Buy Goods) | What Weft checks |
| --- | --- | --- | --- |
| [OAuth](https://developer.safaricom.co.ke/apis/Authorization) | App credentials | App credentials | Validate credentials checks app authentication. Each product still requires access. |
| [C2B Register URL and confirmation](https://developer.safaricom.co.ke/apis/CustomerToBusiness) | Supported | Supported | The receiving number must match the account. A Till may have a null bill reference. |
| [C2B external validation](https://developer.safaricom.co.ke/apis/CustomerToBusiness) | Requires activation | Requires activation | Paybill checks reference eligibility. Till checks channel, pause and amount limits without requiring invoice intent. |
| [M-PESA Express](https://developer.safaricom.co.ke/apis/MpesaExpressSimulate) | CustomerPayBillOnline | CustomerBuyGoodsOnline | For Paybill the business shortcode and destination coincide. For Till use the STK shortcode assigned at go-live and the Till number as PartyB. |
| [Express Query](https://developer.safaricom.co.ke/apis/MpesaExpressQuery) | Supported | Supported | Query by checkout ID with the initiating business shortcode. The adapter supports this query. Desk receipt verification uses a different API. |
| [Pull Transactions](https://developer.safaricom.co.ke/apis/PullTransaction) | Requires enrollment | Requires enrollment | The [published contract mirror](https://github.com/JacksCodeVault/mpesa-daraja-mcp/blob/main/daraja_docs_v3/docs/PullTransaction.md) describes a 48-hour C2B window for both. Confirm account eligibility, pagination and actual Till transaction type strings with the provider. Unknown activity stays visible for review. |
| [Transaction Status](https://developer.safaricom.co.ke/apis/TransactionStatus) | Organization shortcode | Till identifier | Sandbox requests use identifier 4 for shortcode and 2 for Till according to the [independent Daraja schema](https://bytegigs-labs.github.io/daraja-openapi/reference/transaction-status/). Confirm operator access and identifier behavior before rollout. |

Confirm access for each account with Safaricom. The integration checks use synthetic records and mock transports. The Till enrollment, status and Pull response formats still require a provider-enabled test account. Do not use production credentials or a restored site to test them.

## Safe operating limits

- Keep the callback URL specific to the receiving account. Confirm the C2B shortcode equals the collection number. A configuration that requires a different C2B identifier needs provider confirmation before use.
- Send sandbox prompts from outstanding KES Sales Invoices or saved POS drafts. Review the selected number before sending. An unresolved request blocks another prompt for that invoice. Check the STK request history and provider evidence. [Status checks](../engineering/posting.md) never resend a prompt. Only independently verified funds can reach posting.
- A direct Till payment never selects a customer or invoice by phone, amount or incidental reference. Use [cashier matching](../engineering/posting.md#take-a-payment-at-checkout) where enabled. Otherwise [review the payment with finance](../engineering/reconciliation.md).
- The migration preserves the internal link keys `paybill` and `default_paybill` for existing documents and approvals. Use the new DocType name in API calls, saved links and custom scripts. Existing callback paths use persistent document IDs.
