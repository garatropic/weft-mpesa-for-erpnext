# Weft payment API v1

Use the same payment checks as ERPNext’s point of sale (POS) from your own checkout. Start with a [test site](../../README.md#installation). Only the sandbox is available.

[OpenAPI](openapi.json) · [Postman collection](weft.postman_collection.json) · [Acceptance checks](acceptance.md)

For trusted server extensions, see [posting rules and confirmation adapters](extensions.md).

## Quickstart

- **Prefix**: `/api/method/weft_mpesa.api.v1.<module>.<method>`
- **Auth**: `Authorization: token <key>:<secret>` on servers, or the signed-in Frappe session in Desk.
- **Retries**: Pass a unique `idempotency_key` (or `key` for finance/reconciliation) on every POST; reuse the exact same key and body to retry safely.
- **Try it in Desk**: As a System Manager, open **Weft Company Settings → Developer → API explorer** to test checkout, STK, finance and reconciliation methods against synthetic sandbox data.

## Setup

1. [Set up a Paybill or Till](../product/paybill-setup.md) and map it to a dedicated Mode of Payment. Add that mode to the POS Profile for a counter.
2. Give the user access to the company, branch, customer and sale in ERPNext. A cashier needs to save and submit their own draft. Keep account credentials with finance.
3. As **System Manager**, create **Weft Payment Access** for the user (**Actor**), company and account. Select the POS Profile in **Profile** for checkout. Leave **Profile** blank for ordinary Sales Invoices. Multiple users can share a Till. Set who can view, send prompts or claim payments. Choose how far back to search (**Lookback minutes**) and whether to allow split payments.
4. Mark server accounts as **Integration**. They can submit requests. Only named **Individual** users with approval access, the right workflow role and access to linked records can decide them. [Set up approvals](../engineering/posting.md#adopt-a-posting-workflow).

Use HTTPS. Desk uses the signed-in session and Frappe’s built-in request protection. On a server, use a dedicated user and `Authorization: token key:secret`. For browser or mobile apps, use Frappe OAuth or a trusted backend. Keep server secrets out of client code. Rotate keys in User settings. Revoke old tokens and sessions, disable unused grants and verify that access stops.

## Request and recovery rules

Prefix each method with `/api/method/weft_mpesa.api.v1.`. Read the result from `message`. Use the HTTP verb in the OpenAPI file.

| Task | Calls and expected result |
| --- | --- |
| Find an account | `accounts.list_available` returns permitted accounts for a saved checkout or submitted Sales Invoice. Keep using the original checkout owner. |
| Take a walk-in payment | Call `payments.search`. Ask the customer for the receipt code. Use `payments.reserve` to hold it for this sale, then `payments.match`. Wait for a match or approval. |
| Send a phone prompt | Call `stk.request` once. Save the request ID and read `stk.status`. Use `stk.check_status` for a provider check. An unresolved request blocks another prompt. |
| Accept another payment method | If the prompt stays unresolved, use `payments.alternative`, then `payments.match`. Wait for any required approval. Finance checks late payments. |
| Handle approval | Use `approvals.get` for the current actions and revision. Use `approvals.submit` to request review or `approvals.transition` for a decision. Read again after each step. |
| Finish checkout | Read `payments.checkout_state`. Use `mode_applied` for the one native row per payment mode, including amounts from accounts sharing that mode. Submit the sale in ERPNext. Never create a second Payment Entry. |

### After upgrading

Run the site migration before reopening checkout. Leave **Weft Payment Replay** private. Check for custom permissions or shared records that allow direct reads. Older saved results have no company recorded. Weft blocks those retries. Check the original sale, prompt or approval before taking another action. Changing the retry key could repeat the payment.

### If the connection drops

- Save a unique `idempotency_key` for each new action. To retry the same action, send the same key and inputs. This prevents a second prompt or reservation. Keep the request, receipt and reservation IDs and the reservation generation.
- While checkout is active, call `payments.renew` halfway through the reservation period (five minutes by default). Use a fresh key for each renewal. Use `payments.release` when abandoning a sale. Reserve again after expiry.
- After an interrupted submission, read the sale and `payments.get_receipt` before trying again. On reconnect, refresh checkout and prompt status. The events `weft.payment.changed` and `weft.stk.status_changed` tell you when to refresh. If events stop, poll less often after each failure.
- Stop on a permission error. Refresh after a stale revision or conflicting key. Wait before retrying rate limits or temporary errors. A timeout doesn’t tell you whether a customer paid.

Search accepts up to 50 results per page and offsets up to 1000. Filtering can leave a short page. Full receipt codes are the default. Last-four matching requires a unique result. Keep query strings, codes, phone numbers and tokens out of logs. Show users a short recovery message and keep provider responses and stack traces private.

Version 1 may add fields. Incompatible changes require a new version and migration guide.

## Synthetic examples

Set `ERP_SITE`, `WEFT_KEY` and `WEFT_SECRET` privately on your server. Replace the sample IDs with your own test records. To try calls in Desk, a System Manager can open **Weft Company Settings → Developer → API explorer**. POST requests change data.

### List accounts for a saved POS draft

```sh
curl --fail-with-body -H "Authorization: token $WEFT_KEY:$WEFT_SECRET" \
  --get "$ERP_SITE/api/method/weft_mpesa.api.v1.accounts.list_available" \
  --data-urlencode "kind=POS Invoice" --data-urlencode "sale=TEST-SALE"
```

### Send a sandbox prompt for a submitted Sales Invoice

Use Python with `requests` installed. Replace the phone number with an approved sandbox number. Keep the original key if you need to retry.

```python
import os, uuid, requests
base = os.environ["ERP_SITE"] + "/api/method/weft_mpesa.api.v1."
session = requests.Session()
session.headers["Authorization"] = "token " + os.environ["WEFT_KEY"] + ":" + os.environ["WEFT_SECRET"]
prompt = dict(kind="Sales Invoice", sale="TEST-INVOICE", account="TEST-ACCOUNT",
              amount=2450, phone="0700000000", idempotency_key=str(uuid.uuid4()))
try:
    response = session.post(base + "stk.request", json=prompt, timeout=20)
except requests.Timeout:
    response = session.post(base + "stk.request", json=prompt, timeout=20)
response.raise_for_status()
request_id = response.json()["message"]["request_id"]
status = session.get(base + "stk.status", params={"request_id": request_id}, timeout=10)
status.raise_for_status()
print(status.json()["message"]["status"])
```

### Match a receipt in Desk

In an authenticated Desk screen, ask the cashier to choose an eligible result and supply the receipt code. Keep the returned IDs until submission is confirmed.

```js
const sale = {kind: "POS Invoice", sale: "TEST-SALE", account: "TEST-ACCOUNT"};
const call = async (method, args, type = "GET") =>
  (await frappe.call({method: "weft_mpesa.api.v1.payments." + method, args, type})).message;
const candidates = await call("search", sale);
async function confirmReceipt(receipt, code) {
  const intent = {...sale, receipt, code, idempotency_key: crypto.randomUUID()};
  const held = await call("reserve", intent, "POST");
  const claim = {...sale, reservation: held.reservation, generation: held.generation};
  return call("match", {...claim, idempotency_key: crypto.randomUUID()}, "POST");
}
```

## Submit finance requests

[Finance Operations](../product/finance-operations.md) works entirely in Desk. For an optional integration, use a separate user. Keep approvals, verification and posting with finance staff.

1. Create a read-only role in **Role Permission Manager**. For an excess-credit refund, grant read access to Company, Customer, Payment Entry, Weft Verified Receipt, Weft Posting, Weft M-Pesa Account, Weft Company Settings and Weft Refund Request. The user also needs access to the private attachment on the payment. Leave Payment Entry creation and submission disabled.
2. For other operations, grant read access to the relevant Weft Reallocation or Weft Reversal and linked Sales Invoice or Weft Payment Reference records as needed. Use **User Permission** to restrict the company and account. Check direct document access too. Standard Frappe read permissions can expose other records even though the finance status method only returns requests the user made.
3. Enable **Submit and track finance requests** on **Weft Payment Access**. Choose **Integration**, match the company, account and branch exactly and leave **POS Profile** empty. Disabling this grant stops new finance submissions and status checks. Revoke the user's separate ERPNext permissions and tokens when retiring the integration.

Use the same v1 prefix. Each POST takes a stable `key` of 8–120 characters. Retry a transaction conflict with the same key and unchanged inputs. After a lost response, recover the original request before submitting a different one. Use decimal strings for KES amounts and private File IDs for evidence.

| Method | Purpose |
| --- | --- |
| POST `finance.propose_match` | Propose an existing entry for a receipt in review. |
| POST `finance.request_reallocation` | Supply the Payment Entry's current `modified` value as `revision` and an invoice-to-amount map in `targets`. |
| POST `finance.request_refund` | Reserve credit for a full or partial refund. Include the original destination, reason and evidence. |
| POST `finance.report_reversal` | Report an external event for verification. |
| GET `finance.status` | Read your own request using the returned `operation` and `request_id`. |

For example, submit this synthetic body to `finance.request_refund` for a payment with KES 200 available.

```json
{
  "receipt": "TEST-RECEIPT",
  "amount": "120.00",
  "destination": "254700000001",
  "evidence": "TEST-PRIVATE-FILE",
  "reason": "Return excess credit",
  "key": "refund-demo-01"
}
```

Read `message.status` and `message.next_action`. An accepted request holds KES 120 and leaves KES 80 available. Staff use Desk for decisions, reporting the portal transfer, independent verification and accounting recovery. The integration never initiates a transfer. See the [OpenAPI examples](openapi.json) and [Postman requests](weft.postman_collection.json).

## Read daily reconciliation and submit proposals

Use a dedicated **Integration** identity. Give it read access to the company, M-Pesa account and company settings, plus the relevant Account and Cost Center records for proposals. Restrict visibility with User Permissions. In **Weft Payment Access**, match the account and its branch exactly, leave POS Profile blank and enable **Read daily reconciliation**. Enable **Submit settlements and fees** only for writers. These grants cover the whole account. Integration identities cannot list or open daily reviews, opening balances, settlements or fee proposals directly. Use the status method for your own submissions.

Use the v1 prefix and Kenya dates. For example, call GET `reconciliation.daily` with `account=TEST-ACCOUNT&day=2026-03-11`. Keep the returned revision.

| Method | Inputs and result |
| --- | --- |
| GET `reconciliation.daily` | Account and day. Returns totals, counts, provisional count, sign-off state, balance across days, defaults and revision. The balance breakdown shows opening funds, collections, fee deductions, transfers and other debits in KES. |
| GET `reconciliation.discrepancies` | Account, day and revision. Lists items requiring review. |
| GET `reconciliation.candidates` | Same inputs. Lists eligible activity through the selected day. Use unclaimed fee codes on that day for expenses. |
| POST `reconciliation.propose_fees` | Account, day, revision, key and an array of fee codes. Uses the configured expense defaults. |
| POST `reconciliation.propose_settlement` | Account, day, revision, key, transfer code, bank ledger and arrays of receipt and deduction codes. |
| GET `reconciliation.status` | Account, operation and request_id. Returns only your own proposal status. |

Both list methods accept a zero-based cursor and a limit from 1 to 100. Follow next_cursor until null. Refresh a stale revision before preparing a new proposal. For a lost response, replay the identical body with its original key.

```json
{
  "account": "TEST-ACCOUNT",
  "day": "2026-03-11",
  "revision": "REPLACE_WITH_DAILY_REVISION",
  "key": "sample-fees-20260311",
  "codes": ["SAMPLE002"]
}
```

Submission returns the operation, request_id and status. Staff sign, approve and post in Desk. A fee proposal never reduces the customer's payment.

## Sales Order deposits

Enable **Sales Order** explicitly on the user's **Weft Payment Access** without a POS Profile. Require access to the order, customer, company and branch. Use the same sandbox setup as [Desk](../product/order-advances.md).

1. Call `accounts.list_available` with `kind=Sales Order` and `sale=TEST-ORDER`. Use a permitted account with `can_prompt` and check `maximum`. A whole KES amount is required. Respect `partial`.
2. POST to `stk.request` with the following synthetic body.

```json
{"kind":"Sales Order","sale":"TEST-ORDER","account":"TEST-ACCOUNT","amount":20000,"phone":"0700000000","idempotency_key":"order-0001"}
```

3. Retain the returned request ID. Retry the same intent with the same key. Use `stk.status` and `stk.check_status` for delayed results. Use `stk.order_history?sale=TEST-ORDER` for the latest 20 visible requests.
4. A verified deposit reserves funds. Check `posting_status` separately. Use the existing approval calls with `kind=Weft Posting` and the permitted `posting` ID. Only authorized individuals may decide. A posted advance links to `payment_entry` when visible. Check `allocated` and `credit` for a reviewed split.
