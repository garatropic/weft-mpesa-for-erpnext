# v0.7 acceptance matrix

Use this list to check the [v1 requirements](PRD.md). Record results separately for ERPNext v15, v16, the Safaricom sandbox and finance sign-off. Use invented data for automated tests.

For checkout and external API tests, see the [payment checklist](../api/acceptance.md). C2B means the customer pays the business directly. STK Push means the business sends a payment prompt to the customer’s phone.

| ID | PRD area | Required observation |
|---|---|---|
| AT01 | C2B validation and confirmation | Exact valid payment results in one verified submitted entry |
| AT02 | C2B validation and confirmation | Missing, draft, cancelled, return, foreign company or wrong currency rejected without posting |
| AT03 | Verified receipts | Partial receipt retained in full and balance reduced correctly |
| AT04 | Verified receipts | Surplus becomes credit without spilling onto other invoices |
| AT05 | Policy and reference contract | Reject settled by default, allow configured advance and retain in-flight cash |
| AT06 | Policy and reference contract | Demonstrate strict timeout cancellation with provider settings |
| AT07 | M-Pesa Express | Exercise success, decline, failure, delay and uncertainty without blind retry |
| AT08 | Verified receipts | Report the same payment through several channels. Verify it posts once |
| AT09 | Verified receipts | Submit a manual and an automatic payment together. The total applied must stay within the outstanding balance |
| AT10 | Verified receipts | Reject or quarantine malformed, oversized, spoofed and conflicting events with safe alerts |
| AT11 | Verified receipts | Worker or database failure preserves evidence and rolls back partial ledger changes |
| AT12 | C2B validation and confirmation | Amendment or cancellation routes received cash to credit or suspense with review |
| AT13 | M-Pesa Express | Recover lost callbacks and incomplete query results only with independent proof |
| AT14 | Verified receipts | Ordinary Desk, API and import users cannot alter payment history or bypass reconciliation controls |
| AT15 | Adoptable workflows | Approved reallocation and external reversal retain evidence and independent approvals |
| AT16 | Finance operations | Statement, fees, transfers and partial or full reversals balance without duplicate sales |
| AT17 | Company and M-Pesa account setup | Shared users and similar numbers respect company boundaries |
| AT18 | Company and M-Pesa account setup | Block environment crossover, privilege escalation and secret leakage |
| AT19 | Pilot and release checks | Install, upgrade and restore both versions preserving history |
| AT20 | Policy and reference contract | Enforce reference limits, precision, closed periods and settings without silent adjustment |
| AT21 | Policy and reference contract | Pause new requests while recovering outstanding confirmations |
| AT22 | Policy and reference contract | Check that exact payment, customer credit, oldest-first review (FIFO) and approval settings only apply when selected |
| AT23 | Adoptable workflows | Enforce single, independent, multilevel and custom approvals across API and import |
| AT24 | Adoptable workflows | Preserve pending approval version across policy changes |
| AT25 | Pilot and release checks | No outbound refund, reversal or disbursement API in v1 |
| AT26 | Company and M-Pesa account setup | Two local Paybills and a foreign one respect branch, credential and STK routing |
| AT27 | Verified receipts | Credit stays on the account. FIFO pays only a single eligible invoice. For several invoices, finance chooses from the ordered list. Recheck balances when payments arrive together |
| AT28 | Finance operations | Historical and current manual vouchers match once, conflicts go to review |
| AT29 | M-Pesa Express | Native order advance later reconciles to invoice, changed status preserves cash |
| AT30 | Finance operations | Repeated imports prepare settlement and fee drafts once and flag missing evidence |
| AT31 | Policy and reference contract | Test disabled and opted-in messaging, retries and delivery failure without leaks or ledger impact |
| AT32 | Finance operations | Daily matching and optional sign-off expose unresolved items per shortcode |
| AT33 | Pilot and release checks | Clean public install, synthetic CI, license and disclosure checks |
| AT34 | Adoptable workflows | Preserve customized sites and route workflow conflicts to actionable review |
| AT35 | Policy and reference contract | Test extension restrictions, dimensions, safe failures and once-only post-commit effects |
| AT36 | Company and M-Pesa account setup | Measure onboarding, payer instructions, staff and exception journeys with representative users |
| AT37 | Adoptable workflows | Preview and customize templates without replacing existing rules or losing permissions |
| AT38 | Finance operations | Settle verified credit or returned-goods refund against native records only after proof |
| AT39 | Finance operations | Prevent overlapping refunds and stale approvals after credit, destination or amount changes |
| AT40 | Finance operations | Rejection, failure, unknown result, fabricated reference and retry preserve correct credit |
| AT41 | Adoptable workflows | Distinguish reversal from payout, preserve approval version and block outbound initiation |

For AT31 and AT35, verify the [companion app and delivery contracts](../api/extensions.md) with synthetic handlers. Record connected delivery results separately. Settings alone do not send messages.


## V1 Till coverage

Run the following in addition to the original acceptance cases. Keep provider observations separate from synthetic contract tests.

| Journey | Expected result |
| --- | --- |
| Upgrade from Weft Paybill | Preserve account IDs, company defaults, approval state, encrypted passwords, callbacks, receipt links and history. |
| Multiple collection types | Paybill and Till can coexist. Company permissions, environment, account mapping, credentials and branch restrictions apply to both. |
| Direct Buy Goods payment | A null reference passes enabled Till validation within amount limits. A foreign shortcode is rejected. No invoice is chosen. |
| Invoice STK Push | The selected account controls transaction type, business shortcode and destination. Only the corresponding request can receive the matched result. A callback alone creates no verified receipt. |
| Replayed statement or provider result | Keep one transaction per collection number, environment and receipt code. Retain unknown types, fees and conflicts for review. |
