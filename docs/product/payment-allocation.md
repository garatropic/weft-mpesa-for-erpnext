# Should the payment go to an invoice or the customer’s account?

The **Account Number** a customer enters on M-Pesa tells Weft where to put the money. You can offer both options on one [Paybill](paybill-setup.md).

| The customer says | Give them | What happens after posting |
| --- | --- | --- |
| “I’m paying this bill.” | The invoice reference | The amount due on that invoice goes down. |
| “Put this on my account.” | A reusable customer reference with **Credit** enabled | The customer gets credit. Finance can apply it to an invoice later. |

A reference is a code you give the payer. It identifies a bill or customer. It doesn’t set a payment schedule.

## Paybill with an invoice number

1. Check that the Sales Invoice is submitted and has a balance due in KES.
2. Open **Weft Payment Reference**. Use the existing reference or create one with the company, customer and **Sales Invoice**.
3. Give the payer the Paybill number and the saved **Payment reference**. Copy it exactly. **STK reference** is for phone prompts.

For example, a customer can enter `INV1042` if that’s the saved code. For an invoice like `SINV-2026-0042`, Weft generates a shorter code such as `WIV2Q6N8P4KT`. Use the generated code. Removing the dashes yourself can point to a different invoice.

With partial payments enabled, a customer can pay KES 600 toward a KES 1,000 invoice and use the same reference for the remaining KES 400. If they pay KES 500 next and you accept overpayments as credit, KES 400 clears the bill and KES 100 stays on the customer’s account.

Weft checks the balance, company, customer, currency, account and branch again before posting. If the invoice has already been paid or cancelled, finance reviews the receipt. Weft won’t move the payment to another bill.

## Paybill with a customer number

1. In **Weft Company Settings → Payment defaults → Customer references**, choose **Credit**. Customer references are off by default.
2. In **Weft M-Pesa Account → Payment overrides**, leave **Customer references** blank to use the company setting. Save and complete any required approval.
3. In **Weft Payment Reference → New**, select the company and customer. Leave **Sales Invoice** blank.
4. Give the payer the saved code, for example `CUS7G4P2K9MX`. They can reuse it each time. A phone number or customer name won’t work.

If the Paybill is restricted to a branch, use an invoice reference so Weft can check the branch.

### Choose how to apply the money

**Credit** keeps the payment on the customer’s account. To put it toward a bill, open ERPNext’s **Payment Reconciliation** and apply the existing credit. Creating another Payment Entry would count the money twice.

**FIFO** means *first in, first out*. Choose it if you want Weft to pay the only eligible invoice automatically. When several invoices qualify, Weft keeps the whole payment as credit and lists the invoices oldest first for finance to choose from.

| Customer pays KES 800 | Credit | FIFO |
| --- | --- | --- |
| No open invoices | KES 800 credit | KES 800 credit |
| One eligible invoice for KES 500 | KES 800 credit | Invoice paid, KES 300 credit |
| Two eligible invoices for KES 300 and KES 500 | KES 800 credit | KES 800 credit for finance to apply |

**FIFO review order** uses the posting date by default. You can switch to due date for the whole company. Missing due dates come last. Invoice IDs break ties. More than 100 eligible invoices require review.

## Use both on one Paybill

Keep a permanent reference for each customer and give each invoice its own reference. The code the payer enters decides which rule applies. An invoice reference always targets that invoice.

## Decide what to accept and when to post

| Goal | Setting in Weft Company Settings |
| --- | --- |
| Let customers pay part of a bill | **Payment defaults → Partial payments → Accept** |
| Keep extra money as customer credit | **Overpayments → Credit** |
| Require the exact balance | Set partial payments and overpayments to **Reject**. Use strict validation and **Provider timeout → Cancelled**. |
| Reject a new payment on a cleared bill | **New payment on a settled invoice → Reject**. **Advance** allows it through validation for review. |
| Record verified payments automatically | **Advanced controls → Posting → After verification** |
| Ask finance to approve first | **Advanced controls → Posting → Review first**. [Choose who approves](../engineering/posting.md#adopt-a-posting-workflow). |

## Try it safely

On a [sandbox account](paybill-setup.md#3-connect-customer-payments), test a saved reference and a mistyped one. Safaricom must enable external validation for Weft to reject a payment before money moves. If money has already arrived, check **Weft M-Pesa Transaction** and follow the verified receipt to **Weft Posting**. Confirm the submitted Payment Entry and remaining balance before telling the customer what they owe.
