# Weft M-Pesa for ERPNext

**These are requirements for v1.** The [current beta](../../README.md#what-it-covers-in-erpnext) still disables live collections and outbound refunds. The [v1 milestone](https://github.com/garatropic/weft-mpesa-for-erpnext/milestone/1) tracks delivery.

Weft should let a customer pay a bill, add money to their account or pay at a counter. Finance should be able to answer three questions. Did the money arrive? Where did it go? How much does the customer still owe?

The [acceptance checklist](acceptance.md) keeps the 41 original case IDs and adds [26 roadmap cases](acceptance.md#v1-roadmap). Record test results separately.

## Release scope

V1 supports ERPNext v15 and v16 on self-hosted Bench. Weft uses native Frappe roles, permissions, and Workflows and records accounting outcomes through native ERPNext documents. The tagged v1 source will be public before production deployment. The [engineering handbook](../engineering/README.md) describes the technical setup and release checks.

## Payment setup and collections

### Company and M-Pesa account setup

- A finance administrator can configure multiple Paybills and Buy Goods Tills for a company and map each account to its receiving company and collection account. Keep sandbox and production credentials and settings separate.
- The setup should guide an administrator through company, account type, collection number, credentials, accounts, payment policies, and a test transaction before activation.

### Paybill and Till collection rules

**Weft M-Pesa Account** is the shared Desk record. Use it for both Paybill and Till. Each has a company, environment, unique collection number within that environment, ledger, Mode of Payment, branch scope, credentials, approvals, callback URLs, reconciliation schedule and history. Either can be the company default. Account type and collection number are permanent. Upgrades preserve existing Paybills, links, encrypted credentials, callback addresses, transaction history and approval state.

| Journey | Paybill | Till (Buy Goods) |
| --- | --- | --- |
| Customer pays by phone | Validate the supplied account reference against company policy | Accept an absent or null reference. Apply channel, pause and amount controls. Send direct payments to finance unless cashier matching is enabled. |
| Staff request payment from an invoice | Use the Paybill as the STK business shortcode and destination | Use the business shortcode issued with the STK passkey and the customer-facing Till as the destination |
| Reconciliation | Compare the code, amount and reference against independent evidence | Compare the code and amount. A direct Till payment has no assumed invoice. Preserve any supplied reference for review. |

Only an originating STK request correlated by account, checkout ID, merchant request ID and amount establishes invoice intent for a Till. Independently verify funds and recheck eligibility before posting. A phone number, matching amount or incidental reference alone never selects an invoice. Keep ambiguous or unlinked funds available for finance. One source must never verify itself.

### C2B validation and confirmation

Customer-to-business (C2B) payments start on the customer’s phone. Validation can stop a payment before it goes through. Confirmation reports what happened afterwards.

- Generate distinct, stable HTTPS validation, confirmation and STK result URLs for each saved account and environment. Use the ERPNext site address by default. Allow a trusted HTTPS base URL override in Desk.
- Let an authorized Accounts Manager review and register the C2B URL pair with Safaricom from Desk while requests are paused. Show the environment, shortcode, destinations and effective timeout before confirmation. Keep the STK result URL separate. Show saved destinations while editing. Record the registration outcome, safe diagnostic code and attempt time. Flag changed destinations or timeout for registration. Require an independent check with Safaricom and a recorded result before retrying any uncertain attempt. Confirm delivery and external validation separately before activation.
- Accept a C2B confirmation even if the customer paid directly from their phone and Weft has no pending request or prior validation. Retain the notice before acknowledging it. Independently verify the payment, then match the reference or send the receipt to finance for review. Reconcile missing confirmations against independent payment evidence.
- For Paybills, use invoice references by default. When Safaricom external validation is enabled, reject unknown, draft, cancelled, or cross-company invoice references before money moves. A valid submitted invoice with an outstanding balance can receive a partial or full payment.
- Allow customer account references as a company opt-in. Hold these receipts as unallocated customer credit by default. A company may choose first in, first out (FIFO) to list invoices oldest first for review. Automatically allocate only when exactly one invoice qualifies. With several eligible invoices, keep the whole amount unallocated for finance to assign. An explicit eligible invoice reference still targets only that invoice.
- Verify the account's external validation and timeout behavior with Safaricom before activation. If a payment is confirmed after its invoice becomes ineligible, retain the verified receipt and send it to finance review.

### Policy and reference contract

- Start with requests paused in the sandbox. Apply company defaults and show any account overrides. Save a version for each change.
- Save routine changes and emergency pauses immediately. Show sensitive changes alongside current settings. Keep the old rules in effect until the reviewers required by the saved policy approve.
- Store credentials in encrypted Password fields. Keep them out of review summaries and validate saved credentials separately.
- Each collection number belongs to one company per environment. Map the KES bank or cash account, Mode of Payment and unmatched funds separately. Require finance approval for a shared ledger and reconcile each collection number separately. Check branch and company access on the server.

Use exact invoice names where the channel permits. Otherwise issue a unique stable alphanumeric alias. Never truncate, reuse a cancelled reference or infer ownership from a prefix. Reserve a separate namespace for customer numbers. An invalid invoice never falls through to a customer lookup. Reject ambiguous, return, wrong-currency and settled invoices by default. An explicit settled-invoice override accepts a new advance for the identified customer with no allocation to that invoice.

Allow exact-balance requirements and rejection of excess before payment. Customer references can accept advances without an open invoice. FIFO applies only to opted-in customer references within the same eligible company, customer, account and currency. Order review candidates by the company’s posting date or due date preference, without account overrides. Default to posting date, place missing due dates last and break ties by invoice ID. Strict validation cancels on timeout. For Paybills, only approved permissive capture may allow completion without a match. Preserve verified cash as credit or controlled suspense and surface an exception when eligibility changes. Review-first posting never hides the receipt.

Pause new requests without dropping confirmations. Restrict channel access, payer overrides, amounts and request rates. Keep notifications off by default. Enabled email, SMS or WhatsApp follows verified posting once and cannot change accounting. Companion app extensions may restrict eligibility or add dimensions but cannot override verification or duplicate protection.

### Paybill and Till reconciliation in v1

Provide Pull Transactions enrollment, automatic sync, **Sync now**, statement imports and a company-scoped reconciliation history from Desk. Check overlapping windows and repeat the recent period daily. Show the last successful pull, recovered payments, review counts, failed runs and gaps that need statements. Keep a failed batch from advancing the successful cursor.

Compare incoming payments to verified receipts by environment, shortcode, receipt code, amount and reference. Preserve differences and flag possible manual Payment Entries. Recover missing payments in the searchable register. Require independent evidence before verification. Keep fees, transfers and reversals visible for finance. Repeated imports and overlapping pulls must never duplicate a payment or its accounting outcome.

### Transaction register

Give Accounts Managers a searchable, company-scoped register of payments observed through C2B, STK, transaction status, provider pulls, statement imports and independent receipt verification. Deduplicate receipt codes within each environment and collection number. Distinguish reported and verified funds, preserve discrepancies for review and retain original evidence. Exclude failed prompts, unanswered requests and pre-payment validations. Backfill existing Weft evidence on upgrade.

### Verified receipts and allocation

- For invoice or customer payments, submit one ERPNext Payment Entry per eligible verified receipt. At checkout, use the native sale payment row. Link it to the M-Pesa transaction and the referenced invoice or customer. A repeated or concurrent confirmation produces the same accounting outcome.
- Allocate up to the invoice's outstanding balance at posting time. A partial payment reduces that balance by the amount paid. An overpayment leaves the remainder as unallocated customer credit. For example, a verified KES 12,000 receipt against KES 10,000 outstanding settles the invoice and leaves KES 2,000 as customer credit.
- Save independently verified funds with missing or unusable references as unmatched for finance review. Preserve verified receipt evidence through retries, reallocations, refunds, and reversals. A failed accounting write leaves the receipt available for recovery. Prevent manual deletion, cancellation, or changes to the protected receipt through server-side controls. Route changes to allocation through the company's approved workflow.

See the [Daraja product matrix](daraja-accounts.md) for evidence, enrollment requirements and outstanding sandbox checks.

### M-Pesa Express (STK Push)

An STK Push asks the customer to approve a payment on their phone.

- Use the same Desk action, confirmation fields and status history in sandbox and production. Show the active environment. Server configuration selects the provider endpoint, credentials, shortcode and HTTPS callback URL. Staff cannot approve the customer's phone prompt or select the payment outcome in Desk.
- Supply the STK result callback URL when initiating each request. Correlate the result with the original checkout and merchant request IDs. If multiple channels report the same transaction, reuse the original receipt and prevent duplicate posting and notifications.
- Authorized staff can request an M-Pesa payment from a Sales Invoice or Sales Order. The customer authorizes the payment on their phone. ERPNext never collects the customer's M-Pesa PIN.
- Use a native Sales Order advance without recognizing revenue. Preserve confirmed funds and flag changes to order eligibility. Never retry an uncertain initiation blindly. Track pending, successful, failed, cancelled, and unconfirmed requests. A request acknowledgment leaves the payment pending. A verified success goes through the same posting and duplicate-prevention path as a direct payment. Use a status lookup or reconciliation to resolve a missing confirmation.

### Opt-in POS receipt matching

At the point of sale (POS), direct Till payments go to finance by default. An administrator can enable cashier matching for an explicitly scoped POS Profile, collection account and user through Weft Payment Access. The same rules govern [versioned client methods](../api/README.md). Existing invoice, customer and STK intent takes priority. An incidental reference never establishes ownership.

A cashier confirms a customer-provided receipt code against a saved checkout. Full-code confirmation is the default. When partial confirmation is enabled, require the full code for ambiguous suffixes. Reserve verified funds exclusively across all clients. Recheck at submission and associate the native payment row atomically. Keep each receipt linked when the shift closes. Neither POS mode creates an additional Payment Entry.

A receipt of KES 2,500 against KES 2,450 applies KES 2,450 and holds KES 50 for finance. Allow multiple receipts or a mix of M-Pesa and cash. Allow one unresolved prompt per sale. If recovery cannot resolve the prompt, allow another payment method under the configured approval rules. Keep later verified funds unapplied when the sale is already settled.

Use company approval defaults and overrides by operation. Preserve legacy account rules for audit and require administrator confirmation for conflicts. A server integration can initiate a request. Only individual authorized users can decide it. Under maker-checker, the maker cannot approve through another channel.

### Eligible payment amount

Customer links, Desk, POS and external APIs must use the same remaining amount for a sale. Count each verified reservation once, including receipts already matched at checkout. Apply the existing channel and partial payment policies. For a Payment Request, cap the amount at the lower of the remaining request and invoice balances after their respective reservations. Never offer a negative amount.

Recheck under lock before reserving a prompt. Keep one unresolved prompt per sale across channels. An acknowledgment alone leaves it pending. Once money is verified, confirm receipt on screen and allow further payments against the eligible remainder while approval is pending. Posting must replace the reservation with the accounting result in one transaction. Preserve evidence for finance review if the sale changes.

For example, verifying KES 6,000 on a KES 10,000 invoice leaves KES 4,000 payable. The ledger still shows KES 10,000 until posting. After posting, both figures show KES 4,000.

### Customer payment links

- A customer can open a link for a submitted incoming KES Payment Request against a Sales Invoice without signing in. Show the amount due, accept a phone number and send an STK prompt. Default to the eligible amount. Allow smaller amounts under existing policies and reuse the valid link for the remainder.
- Restrict public access to that request. Keep existing APIs authenticated. Resolve routing, permissions, limits and balances on the server. Recheck on each use. Keep phone numbers and links out of logs. Repeated taps or stale pages must not send a second prompt.
- Default link lifetime to 30 days per company. Authorized staff can override expiry, revoke or replace a link. Expired, cancelled and superseded links cannot start a payment. Continue verifying payments already in progress.
- Close the request when the requested amount posts through the linked native Payment Entry. A KES 6,000 deposit on a KES 10,000 invoice leaves KES 4,000 due. Company policy determines whether the same valid link can offer a separate payment for that balance. Preserve the completed request.
- Offer **Copy Payment Link**. Companies may enable email invitations and configured SMS or WhatsApp delivery. Keep automatic delivery off by default. Send after request submission commits, coordinate with ERPNext email and deduplicate by request, link version and channel. Check uncertain outcomes before retry. Invitations are separate from payment confirmations.

### Live payment updates

Refresh open Sales Invoices, Sales Orders, POS, Payment Requests and customer pages after committed changes. Distinguish reported, verified and posted funds. Update balances and advances after posting. Fetch current authorized data on reconnect, keep manual checks available and never initiate payment on refresh. Group dashboard updates, preserve filters and stop listening when users leave.

### SMS payment confirmations

- A finance administrator can enable customer SMS confirmations for a company and override the setting for each M-Pesa account. SMS is off by default.
- For direct Paybill, direct Till and STK Push payments, queue one confirmation only after Weft verifies the receipt and ERPNext commits the submitted Payment Entry. An accepted request, phone prompt or unverified callback cannot trigger a confirmation.
- Send to the matched customer's approved SMS number. A different payer's phone number does not change the recipient. Skip delivery if the customer is unmatched, has opted out or has no approved number. Record the reason for finance in Desk.
- Include the company name, amount received in KES and payment reference. For payments applied to one invoice, include the invoice number and remaining balance. Show any excess held as credit separately. Never describe a partial payment as full settlement.
- Track delivery against the receipt in Desk. Distinguish gateway acceptance from confirmed delivery. Retry confirmed failures without sending a second confirmation for a replayed payment. Check an uncertain delivery outcome before retrying. An SMS failure must leave the receipt, Payment Entry and invoice balance intact.

## Finance operations

- **Unmatched receipts and corrections.** Let finance review receipts that cannot be allocated or posted safely. Match a historical receipt to an existing Payment Entry without posting it again. Reallocation must preserve the original receipt and record the approval and allocation change.
- **Refunds.** Reserve eligible credit against the original payment or a submitted return credit note. Record the reason, amount, destination and private evidence. Follow the [production and refund controls](#production-and-refunds) for API execution or an externally completed transfer.
- **Reversals.** Review and reconcile reversals processed outside ERPNext. Verify the provider event and retain the original receipt and the resulting accounting trail.
- **Statements, settlements, and fees.** Match daily M-Pesa statement activity to receipts and show missing or unmatched items for review. Repeated imports must avoid duplicate postings. Prepare settlement and fee entries for finance approval and reconcile bank transfers separately from customer receipts.

### Operations dashboard

Show each permitted Paybill and Till, registration status, unresolved payments, last successful provider pull and latest attempt. Distinguish empty success, failure and never synced. A statement import cannot advance the last pull time. Link to reconciliation history and individual transactions.

Preview changes and blockers per account. Recheck company, branch, permissions, approvals and saved versions in each worker. Preserve prior approval versions. Show successful, skipped and failed outcomes separately. Retain successful work and retry failed syncs without overlapping jobs.

Support bulk sync, schedules, limits, partial and excess payment policies, notifications and approval rules. Keep credentials and ledger mappings individual. Separate bulk C2B URL registration from Pull enrollment. Apply the same pause, review and uncertain outcome rules as for a single account. Registration alone cannot activate collections.

### Reports and analytics

Provide five native reports with filters, export and links to underlying records. Apply the same company and branch access to detail, totals and downloads.

| Report | What finance can check |
| --- | --- |
| M-Pesa Collections Summary | Distinct verified receipts by date, account, branch and channel |
| Customer Payment Summary | Posted allocations, payments and unapplied customer credit |
| STK Push Performance | Successful, failed, expired and unresolved prompts, including attempts without receipts |
| Unallocated Payments | Age of unmatched funds and amounts awaiting approval shown separately |
| Settlement Summary | Gross collections, fees, transfers, adjustments, bank allocations and differences |

Use the same filtered figures for dashboard trends, totals, success rates, exceptions and branch comparisons. Label the success rate denominator and use Kenya time for date boundaries.

Schedule daily or weekly emails with summaries and authenticated Desk links. Authorized administrators can enable XLSX or CSV attachments per schedule. Generate each recipient’s figures and files under their current permissions at delivery. Skip revoked access and prevent duplicate deliveries.

### Production and refunds

Activate live collections and outbound customer refunds independently per approved account. New installations and upgrades leave production off. Separate credentials, endpoints, callbacks, receipt identities and evidence by environment. Require independent setup review and provider entitlement for each enabled capability. Restored sites must remain isolated. Pausing new activity must preserve callbacks and recovery.

1. Confirm [Safaricom B2C eligibility](https://developer.safaricom.co.ke/apis/BusinessToCustomer) for the refund use case. Map the actual funding wallet to its ledger, including a separate disbursement account where required. Reconcile transfers and fees.
2. Require approval and independent recipient confirmation. Bind the amount, recipient, funding account and original reference to the approved attempt. Recheck available credit, policy version, reversal holds and destination before sending. Never infer a payer from a customer contact.
3. Default to an authorized operator selecting **Send Refund**. Companies may automate only verified original-payer refunds after all checks pass. Enabling automation must leave existing manual requests untouched. **Alternative recipients always require manual execution**, including after a retry. Enforce this before queueing and again before submission.
4. Compare the operator’s number to the approved destination. For automated execution, protect any temporarily retained number with encryption, pass only an attempt ID to workers and remove the recoverable number after submission or expiry. Require fresh confirmation after expiry.
5. Reserve one attempt before contacting the provider. Prevent duplicate execution through the portal and API. Keep the reservation on acknowledgment, timeout or uncertain result. Verify the final outcome independently before releasing failed transfers or submitting one outgoing Payment Entry for success. Retry failed accounting without resending money.

### Adoptable workflows

Provide editable native Frappe Workflow templates that companies can adopt with their own roles and approval stages. Installation and upgrades preserve existing workflows. Companies can choose a maker-checker arrangement, in which one person requests a change and another approves it.

| Workflow | Recommended default |
| --- | --- |
| Verified incoming payments | Automatic posting |
| Unmatched payments | Finance review |
| Reallocations | Maker-checker approval |
| Customer refunds | Maker-checker approval |
| Externally processed reversals | Maker-checker review |
| Settlements and transaction fees | Finance approval |
| Daily reconciliation | Configurable sign-off |

Allow single-authorized, independent maker-checker, multi-stage and custom approval policies. Pin the applicable policy version for in-flight requests. Recheck refundable credit and prior reservations, and invalidate approval when amount or destination changes. Record verified external outcomes even if the accounting step needs recovery.

## Acceptance cases

| Scenario | Expected result |
| --- | --- |
| A customer pays a valid invoice in full or in part | The verified receipt creates one submitted Payment Entry and updates the correct invoice balance. |
| A customer pays a Till without an invoice reference | Capture and verify the payment once. Require an authorized cashier match or leave it for finance. |
| A Till STK callback has a different checkout ID, merchant ID or amount | Retain the report without authorizing an invoice allocation. |
| An existing Paybill site upgrades | The account stays a Paybill and retains its ID, credentials, settings, history and links. |
| A customer pays directly through Paybill without an STK request or prior validation | Weft receives the C2B confirmation, verifies it independently and matches the reference or flags it for review. Redelivery preserves one receipt. |
| A customer uses an unknown, draft, cancelled, or cross-company invoice | External validation rejects the payment before money moves. If funds are already confirmed, finance can review the retained receipt. |
| A customer overpays or uses an enabled customer account reference | The configured policy controls allocation. In the default case, unapplied funds appear as customer credit. |
| A callback is replayed, two confirmations arrive together, or posting initially fails | Recovery produces a single accounting outcome per receipt and never allocates more than the current outstanding balance. |
| Staff send an STK Push and receive a cancellation, timeout, or acknowledgment | The request can be followed up without posting a receipt before a verified success. |
| A customer with SMS enabled pays KES 4,000 against KES 10,000 outstanding | After posting, the customer receives one confirmation showing KES 4,000 received and KES 6,000 outstanding. A replay sends no second SMS. |
| SMS is disabled, the recipient is ineligible or delivery fails | Desk shows the skipped or failed delivery. The posted payment remains unchanged. |
| A statement contains an existing manual payment or is imported twice | The matching process avoids posting a second receipt. Unmatched items stay visible for follow-up. |
| Finance approves a partial refund or reviews an external reversal | Verified provider evidence is linked to the accounting outcome and the original receipt remains traceable. |
| A company already has a custom workflow | Install and migration on v15 and v16 preserve it. An authorized administrator can adopt a template separately. |

## Pilot and release checks

- Confirm Paybill and Till validation, callback verification, status checks, pulls, refund outcomes and reference limits on a separate synthetic sandbox site. Record unavailable capabilities separately. Require provider readiness, finance sign-off and operational authorization before live use.
- Use isolated local copies of client sites to verify custom configurations, migration, permissions, accounting balances, and finance approval flows. Use synthetic fixtures for CI and shared test artifacts.
- Review dependency licenses and any source obligations for a client handoff. Audit the repository and release artifacts before making the tagged v1 public.

ERPNext-initiated reversals, B2B supplier payments and general B2C disbursements remain outside v1. Only approved customer refunds can initiate outbound payments. Frappe Cloud and Docker are later deployment targets. Revisit Odoo when there is a customer requirement.

## References

- [Safaricom C2B](https://developer.safaricom.co.ke/apis/CustomerToBusiness), [M-Pesa Express](https://developer.safaricom.co.ke/apis/MpesaExpressSimulate), and [M-Pesa Express Query](https://developer.safaricom.co.ke/apis/MpesaExpressQuery)
- ERPNext documentation for [Payment Entry](https://docs.frappe.io/erpnext/payment-entry), [Payment Reconciliation](https://docs.frappe.io/erpnext/payment-reconciliation), [Bank Reconciliation](https://docs.frappe.io/erpnext/bank-reconciliation), and [Workflows](https://docs.frappe.io/erpnext/workflows)
