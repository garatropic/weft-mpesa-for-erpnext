# Set up a Paybill or Till in Desk

Use a separate test site with invented records. A **Paybill** lets the payer enter an invoice or customer number. A **Buy Goods Till** lets a shopper pay without one.

**Just trying the app?** Complete step 1 and save the account in step 2 without credentials. Then [import a sample statement](../engineering/reconciliation.md#try-a-statement-import). You can leave new requests paused.

## 1. Prepare the company

1. Ask your administrator for **Accounts Manager** access to the test company. In **Chart of Accounts**, pick an active KES bank or cash account to receive payments.
2. In **Mode of Payment**, enable the M-Pesa method and link the same company to that account. Use separate accounts unless finance has approved sharing on every affected record.
3. Open **Weft Company Settings → New**. Choose the company and **Sandbox**. Keep **Pause new requests** checked. Leave the default M-Pesa account blank for now. Save.

### How changes are approved

Routine changes save immediately. When you change a ledger, payment rule, validation setting or destination, compare the old and new values before saving. Secrets stay hidden. The previous approval rule applies even when changing the rule itself.

| Setting | Who approves the change? |
| --- | --- |
| Single approver | The Accounts Manager can choose **Confirm and save**. |
| Maker-checker | Another Accounts Manager reviews the request. |
| Multi-stage | Two other managers review it. |
| Custom workflow | A separate reviewer checks it alongside your site’s workflow. |

Choose **Request approval** when another person needs to decide. They open the same record and choose **Review changes**. Sensitive changes wait for approval. Other edits save immediately. You can withdraw a request. If the company settings change while a request is pending, withdraw or reject the old request and submit again.

Saving a pause on its own takes effect immediately. Resuming requires review. Neither action registers URLs with Safaricom.

## 2. Add the M-Pesa account

1. Open **Weft M-Pesa Account → New**. Select the company, **Sandbox**, and either **Paybill** or **Till**. Enter the number customers pay. Double-check these four fields before saving. They become permanent.
2. Select the collection account and matching Mode of Payment. If needed, select a KES liability account for unmatched money or restrict the account to one branch.
3. Leave payment overrides blank to use company settings. For strict validation, set the provider timeout to **Cancelled**. Save and complete any review.
4. In **Weft Company Settings**, choose the saved account as the default. For Paybill, [choose the account number customers should enter](payment-allocation.md).

### Check the saved app credentials

For connected tests, check your test app and [enabled services](daraja-accounts.md) in [Daraja](https://developer.safaricom.co.ke/), Safaricom’s developer portal.

- Under **Daraja credentials**, enter the sandbox consumer key and secret. To send phone prompts (STK Push), enter the passkey for the sending number. A Till’s **STK business shortcode** can differ from the number customers pay. Confirm both with Safaricom.
- Save and choose **Validate credentials**. **Save and validate** saves the entire form before checking it. Cancelling the review skips both actions.
- Success confirms that the key and secret work. You still need to check service access, numbers, passkey and callback delivery. Credential checks require a connected site and a provisioned account.

### Find a payment in Desk

Open **Weft M-Pesa Account → Transactions** and enter the receipt code. You can also search **Weft M-Pesa Transaction** across permitted companies. Check the receiving number, amount and reference. **First recorded** is when Weft first saw the payment.

| Status | Next step |
| --- | --- |
| Reported | Check for independent evidence before posting. |
| Verified | Follow the receipt to [check the balance](../engineering/posting.md). |
| Conflict | Compare the original records with the statement before acting. |

If the customer has a receipt code but the payment is missing, try **Verify transaction**. For a phone prompt without a receipt, [check the STK request](../engineering/posting.md#check-an-unanswered-stk-request).

### Verify an M-Pesa transaction

This optional check compares a receipt with Safaricom’s records. It cannot settle an invoice by itself.

1. In **Advanced · Transaction verification**, enter the sandbox operator username as **Status initiator**. Ask Safaricom for Transaction Status access if needed.
2. Enter the encrypted **Status security credential**. If you only have the operator password, follow [Safaricom’s certificate instructions](https://developer.safaricom.co.ke/apis/GettingStarted) for the correct environment. Never enter the plain password, PIN, consumer secret or STK passkey here.
3. Save and check that both [result and timeout URLs](../engineering/sandbox.md#transaction-status-queries) reach the site.
4. Choose **Verify transaction**. Enter the receipt number, expected KES amount and exact reference. Choose **Check status**. Find earlier checks under **Transaction checks**.

**Pending** means the request was accepted. The form refreshes for one minute. **Refresh result** reads the saved result. A repeat check with the same details reuses the pending request for five minutes. A new check after that marks the old request timed out.

**Matched** means the completed payment matches the receipt, receiving number, currency, amount and reference. For **Needs review**, **Inconclusive** or **Conflict**, compare the statement before asking for another payment.

## 3. Connect customer payments

A callback is a message Safaricom sends to your site. Open **Daraja callback URLs and setup** on the saved account. Use the generated HTTPS addresses. If you use another public host, set **Advanced callback settings → Callback base URL** to its HTTPS origin and save. Forward the paths unchanged.

Keep these addresses private. They contain tokens. Use a host you control, check the [server protections](../engineering/sandbox.md#erpnext-callback-routes) and test that the site can receive requests. Never use a public request collector.

| URL | When Safaricom uses it |
| --- | --- |
| C2B validation (`ValidationURL`) | Before a direct customer payment, if Safaricom has enabled external validation |
| C2B confirmation (`ConfirmationURL`) | After a direct payment, even without a prompt |
| STK callback (`CallBackURL`) | After a phone prompt. Weft sends this address with each request. |

### Register direct payments from Desk

1. Keep requests paused. Enable customer-to-business payments (C2B) and save the test credentials. Check the collection number and timeout.
2. Choose **Register URLs with Safaricom**. Check both C2B addresses and the environment. Confirm only if you have permission to change the existing registration.
3. Check the result below. Register again if you change the destinations or timeout. Existing [proxy setups](../engineering/sandbox.md#legacy-proxy-mappings) use their own routes.
4. Ask Safaricom to confirm external validation separately. Only then tick **Safaricom has enabled external validation** and save for review.

| Result | What to do |
| --- | --- |
| Accepted | Test delivery. An acknowledgment alone cannot prove the addresses work. |
| Rejected | Check service access, credentials and existing registrations. |
| Unknown | Check URL Management in Daraja or contact Safaricom. A timeout can happen after registration. Use **Record Safaricom check** only with independent confirmation. Confirm a match only if both destinations and the timeout agree. If no registration exists, you can retry manually. |

## 4. Verify the sandbox

Keep **Pause new requests** checked. Open **Weft M-Pesa Account → Activation** on a separate synthetic sandbox site. Save the account and complete any pending settings reviews first.

1. Choose **Test allocation**. Read the simulated reference, receipt and expected outcome. This does not write a Payment Entry.
2. Choose **Check credentials** to authenticate with Safaricom.
3. For C2B, register the callback addresses. Confirm external validation and timeout behavior with Safaricom. Use **Check C2B delivery and timeout** with a sandbox confirmation received after registration and the independently checked timeout. Strict validation requires **Cancelled**.
4. For STK, choose **Send KES 1 test prompt** with an authorized sandbox number. Use **Check test prompt** after the callback arrives. Investigate an uncertain attempt before retrying.
5. Request activation or approve it as the configured reviewer. Clear **Pause new requests** separately and complete any required review. Test each enabled channel.

On upgrade, existing accounts need passing checks before accepting new prompts. A changed ledger requires another allocation test. A changed passkey requires another STK test. Approve the account again after material changes, even if you restore the original values. Checks that still match the saved setup remain valid. To change **Activation approval**, record the reason and follow the existing approval rules.

- **Paybill** — Use a saved reference for an outstanding test invoice. With strict external validation active, check that a mistyped reference is rejected.
- **Till** — Pay without a reference and look up the receipt code. Finance reviews it unless you’ve enabled [cashier matching](../engineering/posting.md#take-a-payment-at-checkout).
- **Phone prompt** — Open a submitted KES **Sales Invoice → STK Push**. Choose the account, a whole KES amount and an approved test number. Choose **Send prompt**. Compare both request IDs in **STK requests** with the result. Check status before retrying.

Pause new requests after testing. Incoming confirmations can still arrive. Investigate missing or repeated results using [reconciliation history](../engineering/reconciliation.md).

## 5. Plan the switch to production

**Stop here. This release cannot collect live payments.** Keep existing registrations unchanged. A Production record only stores settings.

Before a future switch, confirm Safaricom access, independent payment verification, finance approval and a rollback plan. Keep live settings, credentials and URLs separate. Follow the supported release’s instructions for a controlled payment and verify the receipt, invoice balance and accounting entry before opening collections. If it fails, pause requests, preserve incoming evidence and reconcile pending payments before retrying.

## Desk access

Use **User Permissions** to restrict each Accounts Manager to the right companies. Check [linked records and actions](../doctypes.md) for each reviewer. Keep raw notices restricted. Review customized permissions after migration.

## If a sandbox check fails

- Check test numbers and enabled products in [Daraja My Apps](https://developer.safaricom.co.ke/dashboard/myapps).
- For a rejected Buy Goods prompt, verify the Till, sending number, passkey and transaction type. Keep the account type as Till.
- A timed-out prompt may still reach the customer. Check the original request before collecting again.
- If a transaction search returns only the dates you sent, check the failed run and compare a statement. The result doesn’t prove there were no payments.
