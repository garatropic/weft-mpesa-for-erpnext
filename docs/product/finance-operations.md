# Review a payment in Desk

Open **Weft → Finance Operations** as an Accounts Manager. The list shows unfinished work. Filter by company or account, or enter the full receipt code or Payment Entry name to find a posted payment. Open a row to see the next action. You can also start from **Finance** on the verified receipt or linked Payment Entry.

Use a disposable Sandbox site and invented evidence. Never send money during a test. Weft cannot initiate a refund or reversal.

For account-wide work, open [Daily Reconciliation](../engineering/reconciliation.md#review-a-day). Pending sign-offs, opening balances, [settlements and fees](settlements.md) appear in the same queue.

## Match an existing Payment Entry

Open **Weft Posting** in **Needs review** and choose **Match Payment Entry**. Compare the submitted entry with the receipt. Check the company, customer, reference, receiving account and KES amount. Give a reason and choose **Propose match**.

Follow the company's review steps. Final approval links the existing entry. The invoice balance, cash and number of Payment Entries stay the same. If multiple entries share a reference or the original customer cannot be established, investigate the records before trying again.

## Move credit between invoices

Choose **Reallocate**. Enter the complete new allocation, including invoices whose amounts should stay the same. Remove a row to leave that money as customer credit. Choose **Preview balances** and check the change before sending it for approval.

For example, KES 500 pays invoice A in full. Moving KES 150 to invoice B reopens KES 150 on A and reduces the outstanding amount on B by KES 150. Cash stays unchanged. If the balances changed during review, decline the proposal and start again.

If the customer was wrong, choose **Wrong customer**. Name the correct customer and explain the error. After approval, review both accounts in ERPNext. Complete the native correction under your accounting controls. Use **Link correction** to record the submitted Journal Entry and the reason. Keep the original payment intact. Use a submitted two-line KES Journal Entry dated on or after the payment. For KES 700, debit the original customer KES 700 and credit the intended customer KES 700. Check that cash did not move.

## Configure approval and verification

Company settings supply the approval policy unless an operation has an override. Historical matches inherit the company rule. Under maker-checker, one person requests approval and another decides. Only authorized individuals can decide a request.

Leave an operation blank to inherit the company policy. **Single approver** and **Maker-checker** work without a template. **Multi-stage** and **Custom workflow** need a compatible template for each affected document. Matching can inherit the posting template. Use **Preview finance workflow** to check the steps before the first request.

For example, to require two independent refund reviewers, open a saved **Weft Company Settings** record as an Accounts Manager with Workflow creation rights.

1. Set **Refund approval** to **Multi-stage**. Choose **Create finance template**, select **refund** and choose **Create**. Weft fills **Refund template**. To reuse an existing inactive Workflow, select it directly.
2. Choose **Preview finance workflow** and select **refund**. Check the roles and actions. One person chooses **Request approval**, another chooses **Recommend approval**, and a third chooses **Approve** or **Decline**. Anyone taking a review step needs Accounts Manager access plus the role for that stage.
3. Save and confirm the changes. Complete any independent settings review. Existing requests keep their original steps.

To customize the template, open the linked **Workflow**. Keep it inactive so it applies only where selected. Start at **Weft Proposed** and route draft stages to **Weft Approved** or **Weft Declined**. Use role checks, a single destination for each action at a stage, and no scripts, conditions or field updates. Preserve the required number of reviews on every approval path. For changes that need separate review, duplicate the template and select the new copy through company settings. Editing a shared template affects future requests wherever it is selected.

- Enable **Allow independent portal verification** to use the manual evidence route. The current incoming transaction check cannot verify outgoing refunds or reversals. Without a verification route, keep the transaction pending.
- Enable **Allow approved refund destination exceptions** only if company policy permits refunds to another recipient. Explain the exception and attach supporting evidence. Another authorized person must approve it.

See [Record a refund or reversal](refunds.md) for reservations, verification and recovery.
