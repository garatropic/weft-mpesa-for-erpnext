# Check where a payment went

**Use a test site.** Posting changes the balances in ERPNext. Use sample data and keep the default queue worker running.

| What do you have? | Where to look |
| --- | --- |
| A receipt code | Open **Weft M-Pesa Account → Transactions**. Search for the code and check the amount and receiving number. |
| A phone prompt with no receipt | Open **STK requests** on the invoice. [Check the prompt](#check-an-unanswered-stk-request) before asking the customer to pay again. |
| A verified receipt | Open **Weft Posting**. Check the invoice, amount applied and any money left as credit. |
| A counter sale | Open **Weft Checkout Claim**. Follow the sale and its payment row. Check the difference for that payment method when the shift closes. |

**Reported** means Weft heard about a payment. **Verified** means independent evidence confirms it. To see what the customer still owes, check the submitted **Payment Entry** and invoice balance, or the submitted sale for point of sale (POS).

## Take a payment at checkout

1. [Give the cashier access](../api/README.md#setup). Save the sale as a draft. Use a POS Invoice, or a Sales Invoice in POS mode on v16.
2. Choose **M-Pesa** and the collection account. If the customer already paid, ask for their receipt code. Enter the full code and choose **Use payment**. If your company allows the last four characters, use the full code whenever more than one receipt matches.
3. If they haven’t paid, choose **Send STK Push**. Confirm the phone number and amount. The customer enters their PIN on their phone.
4. Wait for a match and any required approval. If split payments are enabled, take the balance by another receipt or cash. Submit the sale in ERPNext. It records the payment on the sale. Creating a second Payment Entry would count it twice.

For a KES 550 receipt on a KES 500 sale, the sale shows KES 500. Finance reviews the remaining KES 50 under **POS excess review**.

A reservation holds the receipt for this sale. It renews while the checkout is active. Choose **Release** if the customer abandons the sale. If the connection drops during submission, first check whether ERPNext submitted the sale. Refresh the payment list before trying again.

## Choose how to post

In **Weft Company Settings → Advanced controls → Posting**, choose **After verification** for automatic posting or **Review first** for approval. Check the M-Pesa account for overrides.

For **Review first**, open **Weft Posting**. Check the receipt, customer, invoice, amount and remaining credit. Approve or decline. Final approval submits the Payment Entry. If the amount changes, review it again. Declining keeps the receipt for investigation.

[How partial payments and customer credit work](../product/payment-allocation.md)

## Adopt a posting workflow

New companies default to **Maker-checker**. One person requests approval and another decides. A one-person business can choose **Single approver**. Set exceptions for invoices, unmatched payments, checkout, excess or alternative payments. If an old account rule conflicts, a System Manager must check the differences and choose **Confirm company rules** before that operation can continue.

For extra stages or custom roles, use a company workflow.

1. With permission to edit company settings and create Workflows, open the saved settings and choose **Preview posting workflow**. Review the steps before adopting them.
2. Edit the linked Frappe Workflow. Leave it inactive globally so it applies only to the selected company and environment. An active site-wide workflow on Weft Posting puts new postings on hold.
3. Start at **Weft Proposed**. Keep **Weft Approved** and **Weft Declined** as final states. Use draft stages and roles. Avoid scripts and field updates. Each action at a stage needs a single destination and each stage needs a path to a decision.
4. For independent approval, start with a request. For multi-stage approval, every path to approval needs the request and at least two review steps. Check [record permissions](../doctypes.md#access-checks) for each reviewer.

Pending requests keep their original steps. Only authorized individuals can decide. Integration accounts can submit requests.

## Resolve exceptions

- **Needs review** — Compare the original receipt with existing payments. Check whether the invoice is still open. For an unmatched payment, choose **Propose invoice** and send the match for review.
- **Retry scheduled** — Weft retries temporary accounting failures. Check the attempt history and any linked Payment Entry first. After fixing the cause, **Retry posting** or **Process receipt** can submit a payment immediately.
- **Checkout awaiting approval** — Open **Weft Checkout Claim** and confirm the sale, receipt and amount. If the reservation expires, ask the cashier to match it again.

## Check an unanswered STK request

An STK Push is a payment prompt sent to the customer’s phone. On an outstanding Sales Invoice, choose **STK Push** to send one. If the result is unclear, open **STK requests → Check Status**. This checks the existing request without sending another prompt.

Automatic checks run after roughly 1, 5 and 15 additional minutes when **Bounded status queries** is enabled and the scheduler and worker are running. Manual checks share a one-minute cooldown. Missing request IDs, a changed sending number or exhausted checks require reconciliation.

At checkout, use **Alternative payment** only when offered. Follow the approval prompt. The original payment may still arrive. Finance must check any late receipt against the completed sale.
