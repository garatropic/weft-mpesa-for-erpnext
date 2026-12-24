# Record a refund or external reversal

Use [Finance Operations](finance-operations.md) on a synthetic Sandbox site. Simulate the portal steps with invented records. **Approval, a reported reference and verified money are separate states.** Only the linked submitted ERPNext entry changes the accounts.

## Reserve a refund

1. Attach supporting evidence privately to the source Payment Entry. A file on an unrelated payment is rejected. Choose **Finance → Request refund**.
2. Check the available credit. For returned goods, select a submitted credit note against an invoice paid by this receipt. If there is no credit, use **Create credit note** when permitted, follow ERPNext's return workflow and reopen the payment after submission.
3. Enter the KES amount, confirmed destination in 254 format, private evidence and reason. Use the original payer unless the company permits an approved exception. A customer contact alone cannot establish the payer.
4. Choose **Reserve and request approval**. Approval permits manual execution. It does not post an entry. To change an amount or destination before execution, cancel the request and submit a new one for approval.

A customer pays KES 700 against a KES 500 invoice. A KES 120 request holds part of the KES 200 excess. KES 80 remains available. Declining the request restores KES 200. Completing it reduces cash by KES 120 and leaves KES 80 credit. Refunding the final KES 80 clears that credit.

## Record the outcome

1. A different finance user chooses **Confirm recipient** after checking the payer or documented exception. Receipts do not store a recoverable payer number. Re-enter the approved number for comparison.
2. The operator chooses **Start execution** before the manual M-Pesa Business portal step. Weft cannot prevent another person from transferring money directly in the portal. Coordinate with other operators.
3. Choose **Report transfer** and enter the provider code and date. An independent reviewer checks the completed provider record directly. Choose **Verify** and enter the event type, shortcode, original receipt, outgoing reference, date, amount, recipient and private proof. For the original payer, confirm the original number too.
4. Check the submitted outgoing Payment Entry and remaining credit. If the outcome is unknown, leave the reservation in place. Use **Confirm failed transfer** only after an independent reviewer establishes final failure. For **Accounting retry**, correct the native issue and choose **Retry accounting**. Never repeat the transfer.

## Review a reversal

Choose **Report reversal**. Enter the original code, account, separate reversal reference, date, amount and reason. If the original payment is missing, investigate it and choose **Locate receipt** after matching it. An incomplete or mismatched event needs review. If an independent portal check rules out a linked report, a different finance user can choose **Dismiss report** with private proof and a reason. A verified reversal continues to block reuse of the payment even if the proposed accounting is declined. Only a verified, approved full reversal can reopen the original allocation automatically.

If a reversal overlaps a refund, stop work on that payment. Check both portal outcomes before choosing **Resolve conflict**. Record the reason and proof. Holds remain in place until someone else approves the resolution. Approval cancels unexecuted reservations. Leave the correction blank if no refund went out.

If money already went out, preserve both events. Review the customer ledger and link a submitted two-line Journal Entry for the full reversal dated on or after the reversal. It must debit the original customer receivable and credit the collection account. Check the resulting customer balance. Weft records the reviewed correction without creating another payment. A conflicting verification result requires investigation. Never use another reference to bypass the hold.
