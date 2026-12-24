# Weft DocTypes and permissions

A DocType is a kind of record in ERPNext. Use Desk search to open the names below. To investigate a payment, start with the **M-Pesa receipt code** in **Weft M-Pesa Transaction**. If the payer has only received a phone prompt, start with **Weft STK Request** on the invoice or order.

[Setup](#setup) · [Payments](#payments) · [Reconciliation](#reconciliation) · [Internal records](#internal-records) · [Access checks](#access-checks)

## How to read the tables

The tables show the [permissions shipped with Weft](../weft_mpesa/weft_m_pesa/doctype). A **System Manager** can create, read, edit and delete **Weft Payment Access** grants. Cashiers use the actions those grants allow. They don’t need Accounts Manager access to the collection account. Check custom permissions separately.

- **Create** permits a new record. **Write** permits edits to an existing record, subject to validation and approvals.
- **Read** alone lets you inspect a record. A button may still run a specific server action. Weft checks the action separately and records the result itself.
- **No direct access** means there is no standalone role grant. The app handles internal records. Child rows appear through their parent.

Use Company User Permissions to limit each finance user to the companies they manage. Check access as the affected user.

## Setup

| DocType | Accounts Manager | Purpose and use |
| --- | --- | --- |
| Weft Company Settings | Read, create, write | Sets defaults for a KES company and environment. Choose the default account, pause requests, set payment and review policies, and inspect pending changes. |
| Weft M-Pesa Account | Read, create, write | Connects one Paybill or Till to a company, collection ledger and Mode of Payment. Stores sandbox credentials, provider settings and account overrides. Open it to check transactions, import statements or sync activity. |
| Weft Payment Access | No direct access (System Manager: Read, create, write, delete) | Grants an individual user or integration access to a company, M-Pesa account, optional POS Profile and branch for checkout, STK prompts, Sales Order deposits, finance requests or daily reconciliation. |
| Weft Payment Reference | Read, create | Reserves a permanent customer or invoice reference and a short STK reference. Check the company and customer before saving. An invoice must belong to both. You cannot edit or reuse a saved reference. |

Create company settings first, then the account, then select it as the default. Blank account overrides inherit company settings. The company, environment, account type and collection number on a saved account cannot be reassigned.

Sensitive settings changes follow the **previously saved** company approval policy. A single approver can confirm their own change. Maker-checker needs another manager. Multi-stage needs two distinct reviewers besides the requester. Custom workflow adds an independent check to the site's workflow. See [setup and change approval](product/paybill-setup.md).

## Payments

| DocType | Accounts Manager | Purpose and use |
| --- | --- | --- |
| Weft Checkout Claim | Read | Shows which sale holds a receipt, who claimed it, how much was applied and what remains for finance. Follow the payment row and shift closing entry. |
| Weft STK Request | Read | Tracks a phone prompt from an invoice or checkout. Look here for the amount, provider request IDs, attempts, next check and reported result. Acknowledgment leaves the payment pending. |
| Weft M-Pesa Transaction | Read | Combines observations for a receipt code, shortcode and environment. Compare sources, amount, reference and status. Follow the receipt or transaction check link when available. |
| Weft Transaction Check | Read | Records a receipt inquiry made from **Verify transaction** on the account. Compare expected and reported amounts, currency, recipient and reference. This is separate from checking a phone prompt. |
| Weft Verified Receipt | Read | Preserves independently verified payment evidence. Check the original amount, reference and receiving account. **Process receipt** retries processing and may submit a Payment Entry immediately. |
| Weft Receipt Event | Read | Records an awaiting-matching or conflict outcome. Compare disputed details with the original receipt when linked. A conflict can exist before a receipt is verified. |
| Weft Reallocation | Read | Compare invoice and credit balances before approval. Follow a customer correction to its Journal Entry. |
| Weft Refund Request | Read | Review reserved credit, approval, recipient confirmation, independent verification and the outgoing Payment Entry. |
| Weft Reversal | Read | Compare the external event with the source receipt, approval and accounting outcome. [Resolve conflicts](product/refunds.md). |
| Weft Posting | Read | Shows the proposed customer, invoice allocation, remaining credit, approval history and linked Payment Entry. Check the detail when the status is **Needs review**. [Confirmation status](api/extensions.md) shows channel outcomes separately from the ledger. |

**Which record proves the invoice was paid?** Follow the posting to the submitted ERPNext **Payment Entry** and check the invoice's outstanding balance. A verified receipt can still be awaiting approval, held for matching or left as customer credit. For a counter sale, check the submitted sale and its payment row. A direct Till payment goes to finance unless cashier matching is enabled.

## Reconciliation

| DocType | Accounts Manager | Purpose and use |
| --- | --- | --- |
| Weft Reconciliation | Read | Records one import or provider sync, including its account, period, source, status, counts and exceptions. Open a failed run to find rejected lines. |
| Weft Reconciliation Item | No direct access | One activity row in the reconciliation's **Activity** table. Compare the code, type, amount, reference and outcome. Follow links to the transaction and Payment Entry when available. |
| Weft Daily Review | Read (via daily access handler) | Records daily reconciliation sign-off for one M-Pesa account and Kenya date, including reviewed lines, exception explanation and approval state. |
| Weft Opening Balance | Read (via daily access handler) | Records the starting closing balance and private statement proof for an M-Pesa account before submitting settlements or fee proposals. |
| Weft Settlement | Read (via daily access handler) | Tracks an outgoing M-Pesa-to-bank transfer proposal, linked gross receipts, fee deductions, approval state and the resulting ERPNext Internal Transfer Payment Entry. |
| Weft Fee Proposal | Read (via daily access handler) | Tracks unclaimed M-Pesa fee rows for a day, expense ledger, cost center, approval state and the resulting ERPNext Journal Entry. |

An invalid row rejects the whole file. Correct the indicated lines and import again. A valid row that conflicts with previous evidence is flagged for review while the other valid rows are processed. Importing alone makes no ledger entries. See the [statement format and examples](engineering/reconciliation.md).

## Internal records

| DocType | Accounts Manager | Purpose and use |
| --- | --- | --- |
| Weft Activation Check | Read | Shows the sandbox account, actor, time, configuration version, outcome and evidence reference for each activation check or decision. |
| Weft Provider Evidence | Read | Holds the payment details returned by a separate provider lookup. Compare them with the original report. |
| Weft Payment Replay | No direct access | Stores the result of a payment action for safe retries. The API checks the caller, company, current access and request details before returning it. |
| Weft Sandbox Notice | No direct access | Holds unverified provider observations received through sandbox callbacks. Use the transaction register or STK request to investigate. A notice alone cannot authorize posting. |
| Weft Statement Activity | No direct access | Stores a digest against the account and transaction code to recognize repeated or conflicting statement activity. Review the outcome in the reconciliation run. |

## Access checks

If a button is missing or an action is denied, check the relevant row below using the affected user's account. Avoid granting write access to payment history.

| Task | What to check |
| --- | --- |
| Match a receipt at checkout | Check the saved draft owner, POS Profile, payment mode and enabled [payment grant](api/README.md#setup). |
| Send a prompt from a Sales Invoice or use **Check Status** | The user can read the company and Sales Invoice and write to the selected M-Pesa account. Sending requires an eligible invoice and enabled sandbox channel. A status query needs the request and both provider IDs. |
| Import, sync or verify a transaction | Check company access and account write permission. Provider calls also need a connected sandbox with the relevant credentials. A CSV import works offline. |
| Preview or adopt a posting workflow | Check company access, write permission on company settings and create permission on native **Workflow**. An existing posting template or active site workflow prevents adoption. |
| Approve a posting | Check company and linked record access, the current stage and the role saved for that transition. New companies default to maker-checker. Another authorized person decides the request. Check the operation override. |
| Submit a payment through Desk | Check access to the customer, invoice when applicable, collection account and Mode of Payment. The user submitting the native **Payment Entry** needs its create and submit permissions. |

Settings approval and payment approval are separate. See [posting and workflow instructions](engineering/posting.md) for the steps. Weft uses ERPNext's existing Company, Customer, Sales Invoice, Account, Mode of Payment, Workflow and Payment Entry records. Their permissions are managed separately.

[Documentation home](README.md) · [Getting started](../README.md)
