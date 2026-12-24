# v0.7 acceptance matrix

Use this list to check the [v1 requirements](PRD.md). Keep the original v0.7 case IDs for traceability. AT25 and AT41 now allow approved customer refunds. Record results separately for ERPNext v15, v16, the Safaricom sandbox, production readiness and finance sign-off. Use invented data for automated tests.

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
| AT25 | Pilot and release checks | Only approved customer refunds can initiate outbound transfers on an enabled, provisioned account. Block initiated reversals, supplier payments and general payouts |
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
| AT41 | Adoptable workflows | Preserve the approved refund policy version. Require manual execution for alternate recipients. Recording an external reversal can never initiate a payout |

For AT31 and AT35, verify the [companion app and delivery contracts](../api/extensions.md) with synthetic handlers. Record connected delivery results separately. Settings alone do not send messages.


## V1 roadmap

Each row links a required observation to its [v1 milestone](https://github.com/garatropic/weft-mpesa-for-erpnext/milestone/1) issue. These are release criteria, not recorded results. Keep issues open until the applicable original cases and the new observation have evidence. Use isolated sites for tests. Live money movement requires separate operational authorization.

| ID | Issue | PRD area | Required observation |
| --- | --- | --- | --- |
| AT42 | [F1 #2](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/2) | [Release scope](PRD.md#release-scope) | Link every issue to a requirement and test. Review all original cases and record gaps before changing payment behavior. |
| AT43 | [F2 #3](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/3) | [Customer payment links](PRD.md#customer-payment-links) | A partial payment, completion and cancellation update both native balances exactly once. No duplicate invitation is sent. |
| AT44 | [F3 #4](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/4) | [Eligible payment amount](PRD.md#eligible-payment-amount) | KES 6,000 verified on KES 10,000 leaves KES 4,000 eligible before and after posting. A POS claim cannot reserve it twice. |
| AT45 | [F4 #5](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/5) | [Eligible payment amount](PRD.md#eligible-payment-amount) | Two channels racing for the same balance send one prompt. An uncertain result blocks a retry. Replay creates no duplicate entry. |
| AT46 | [O1 #6](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/6) | [Operations dashboard](PRD.md#operations-dashboard) | A restricted manager sees only permitted accounts, counts and transaction links. Empty success and failure are distinct. |
| AT47 | [O2 #7](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/7) | [Operations dashboard](PRD.md#operations-dashboard) | One failing account does not undo successful syncs. Retry skips successes and rechecks access. |
| AT48 | [O3 #8](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/8) | [Operations dashboard](PRD.md#operations-dashboard) | Preview each account’s schedules, limits, partial and excess payment rules, notifications and approvals. Reject stale changes. Exclude credentials and ledger mappings. |
| AT49 | [O4 #9](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/9) | [Operations dashboard](PRD.md#operations-dashboard) | Review affected destinations and eligibility before submission. Block retries of unknown outcomes until an independent check is recorded. |
| AT50 | [R1 #10](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/10) | [Reports and analytics](PRD.md#reports-and-analytics) | M-Pesa Collections Summary and Customer Payment Summary reconcile to distinct receipts, posted allocations and remaining credit. |
| AT51 | [R2 #11](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/11) | [Reports and analytics](PRD.md#reports-and-analytics) | STK Push Performance includes failed, expired and unanswered attempts. Unallocated Payments shows age and distinguishes approval holds. |
| AT52 | [R3 #12](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/12) | [Reports and analytics](PRD.md#reports-and-analytics) | Settlement Summary reconciles gross collections, transfers, fees and adjustments to each bank allocation without double counting. |
| AT53 | [R4 #13](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/13) | [Reports and analytics](PRD.md#reports-and-analytics) | Totals, trends, success rates and branch comparisons match the corresponding filtered reports including Kenya date boundaries. |
| AT54 | [R5 #14](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/14) | [Reports and analytics](PRD.md#reports-and-analytics) | Email a daily or weekly summary with secure Desk links by default. Optional XLSX and CSV files contain only rows each recipient may access at send time. |
| AT55 | [P1 #15](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/15) | [Customer payment links](PRD.md#customer-payment-links) | Default to 30 days per company with a staff override. Revocation or replacement blocks the old link without losing in-flight payments. |
| AT56 | [P2 #16](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/16) | [Customer payment links](PRD.md#customer-payment-links) | Customers can enter their phone number without signing in. Enforce current limits, partial payment policy and safe retries on every attempt. |
| AT57 | [P3 #17](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/17) | [Customer payment links](PRD.md#customer-payment-links) | After a KES 6,000 deposit on a KES 10,000 invoice, the request closes. Company policy controls a separate KES 4,000 payment on the same link. |
| AT58 | [P4 #18](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/18) | [Customer payment links](PRD.md#customer-payment-links) | Staff can copy the active link. Configured email, SMS and WhatsApp invitations never duplicate native mail or posted confirmations. |
| AT59 | [L1 #19](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/19) | [Live payment updates](PRD.md#live-payment-updates) | Refresh invoices, orders and POS after commit. Show verified funds separately and change balances only on posting. |
| AT60 | [L2 #20](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/20) | [Live payment updates](PRD.md#live-payment-updates) | Customers and staff recover from a missed update without resending a prompt or exposing another request. |
| AT61 | [L3 #21](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/21) | [Live payment updates](PRD.md#live-payment-updates) | Both operations and analytics dashboards refresh in batches with filters preserved. Inactive screens stop listening. |
| AT62 | [C1 #22](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/22) | [Production and refunds](PRD.md#production-and-refunds) | Confirm eligible funding accounts and independent proof with the provider. Permit only approved customer refunds. Keep unrelated disbursements and initiated reversals blocked. |
| AT63 | [C2 #23](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/23) | [Production and refunds](PRD.md#production-and-refunds) | Upgrades leave production off. Collections and refunds activate separately per account after independent review. Restored sites remain isolated. |
| AT64 | [C3 #24](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/24) | [Production and refunds](PRD.md#production-and-refunds) | Exercise Paybill and Till success, delayed evidence, pause and replay. A matching sandbox receipt cannot affect production. No live transfer is authorized by this issue. |
| AT65 | [C4 #25](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/25) | [Production and refunds](PRD.md#production-and-refunds) | Manual execution is the company default. Automation requires a verified original payer and all approvals. Alternate recipients require manual execution even when automation is on. Test direct calls and queued retries. |
| AT66 | [C5 #26](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/26) | [Production and refunds](PRD.md#production-and-refunds) | A timeout retains the hold. Final evidence produces one outgoing entry against the actual funding wallet. Accounting retry never sends money again. |
| AT67 | [V1 #27](https://github.com/garatropic/weft-mpesa-for-erpnext/issues/27) | [Pilot and release checks](PRD.md#pilot-and-release-checks) | Record v15, v16, provider and finance results separately. Keep the milestone open until required checks pass. |

## V1 Till coverage

Run the following in addition to the original acceptance cases. Keep provider observations separate from synthetic contract tests.

| Journey | Expected result |
| --- | --- |
| Upgrade from Weft Paybill | Preserve account IDs, company defaults, approval state, encrypted passwords, callbacks, receipt links and history. |
| Multiple collection types | Paybill and Till can coexist. Company permissions, environment, account mapping, credentials and branch restrictions apply to both. |
| Direct Buy Goods payment | A null reference passes enabled Till validation within amount limits. A foreign shortcode is rejected. No invoice is chosen. |
| Invoice STK Push | The selected account controls transaction type, business shortcode and destination. Only the corresponding request can receive the matched result. A callback alone creates no verified receipt. |
| Replayed statement or provider result | Keep one transaction per collection number, environment and receipt code. Retain unknown types, fees and conflicts for review. |
