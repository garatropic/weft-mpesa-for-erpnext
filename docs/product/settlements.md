# Record transfers and charges

Use **Weft → Daily Reconciliation** to account for money already withdrawn from M-Pesa. Weft cannot initiate a bank transfer. Work on a synthetic Sandbox account.

## Set up the account

1. In **Weft M-Pesa Account**, check the collection ledger. Use a dedicated KES collection ledger for settlement so finance can compare its balance to this account alone.
2. Under **Settlements and fees**, choose **Default settlement bank ledger**. If needed, enter other permitted company bank ledger names, one per line. Select **Fee expense account** and **Fee cost center**.
3. In **Weft Company Settings**, review **Daily reconciliation and settlement**. Use [finance templates](finance-operations.md#configure-approval-and-verification) for the daily review, opening balance, settlement and fee proposal. Each operation can inherit company approval or use its own rules. Saving sensitive settings may require another reviewer.

### Optional controls

Enable **Allow sign-off with explained exceptions** to let reviewers leave unresolved items open. Choose whether settlements, fees or both need current daily sign-off. A settlement checks the days contributing to the pool through the transfer date. The sign-off setting alone does not enable a posting gate.

By default, final approval attempts to post. Enable the separate posting step for either operation if an authorized accountant should choose **Post** later. The server checks native permissions when writing the entry.

### Funds held before the first day

Before submitting any transfers or fees, attach the private statement evidence to the M-Pesa account. Select the first Kenya date to include in **Daily Reconciliation**. Choose **Opening balance**, enter the previous closing amount with two decimal places and select the attachment. Resolve ledger differences before approval.

For example, an approved KES 250,000 opening plus KES 100,000 in matched, posted collections less KES 500 in fees leaves KES 349,500. Earlier statement rows remain visible. They cannot add the opening money twice. Approval creates no new customer receipt or journal.

## Review one transfer

1. [Import the statement and resolve differences](../engineering/reconciliation.md#review-a-day). Select **Prepare settlement**. Choose the outgoing transfer and confirm the destination bank.
2. Review the suggested receipts and deductions. The transfer day is selected by default. Select earlier rows when needed and clear **Include** on unrelated rows. A statement date alone cannot identify a batch. The selected sources explain the transfer. The available balance includes retained funds across days.
3. Choose **Submit for approval**. Open the proposal from **Finance Operations**. Check **Reviewed lines** before approving. Posting links a native Internal Transfer Payment Entry.
4. Allocate the deposit through ERPNext bank reconciliation. Open the settlement to check the outstanding amount and linked bank transactions. A split deposit stays partial until all funds arrive. A combined deposit counts only the allocation for this transfer.

## Review the fees separately

Choose **Review fees** for the account and day. Check the expense account and cost center. Users with account write permission can change them before submission. Clear **Include** for disputed charges. Submit the remaining total for approval. Late charges can go into a new proposal.

For example, a KES 500 invoice paid in full stays paid. A KES 495 outgoing transfer credits collection and debits bank. The KES 5 charge stays reserved until finance approves its Journal Entry. That entry debits expense and credits collection, leaving KES 0 in collection. Either operation can post first.

## Recover unfinished work

- If source evidence changed, review the new activity. Use **Withdraw proposal** as the preparer or **Decline** as a reviewer. For an approved item waiting to post, choose **Return for correction**. Submit corrected values for fresh approval. The reported withdrawal still reduces availability.
- If posting is held, check **Next step**. Resolve missing sign-offs or unexplained ledger differences before choosing **Post**. For **Accounting retry**, check accounts, dates and permissions, then choose **Retry accounting**. Never enter a second voucher to retry a submitted proposal.
- If a posted voucher was cancelled or no longer matches, investigate the original accounting entry. Weft keeps the evidence reserved and will not post a replacement on retry.
- If the collection ledger already contains a transfer with the same reference, investigate the existing entry before proceeding.
