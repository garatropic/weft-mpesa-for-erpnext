# Reconcile an M-Pesa account in Desk

Use a statement to check what arrived, what’s missing and which payments need review. Sign in as an **Accounts Manager** and open **Weft M-Pesa Account → Reconciliation**.

## Try a statement import

You need a [saved test account](../product/paybill-setup.md#1-prepare-the-company). No Safaricom credentials are required.

1. Save the example under [Import a statement](#import-a-statement) as `statement.csv`. Replace `123460` on both lines with your test number.
2. Choose **Import statement**. Set both dates to **11 March 2026** and select the file.
3. On a fresh account, expect **2 imported rows**, **1 new payment** and **0 rejected rows**. The other row is a fee.
4. Import the file again. Expect **0 imported rows** and **2 skipped rows**. Find `SAMPLE001` in **Transactions**. It should still say **Reported**. The ledger stays unchanged.

## Import a statement

Choose **Import statement** and select the inclusive date range in Kenya time. Download the template. Save the file as UTF-8 CSV with these columns in this order. Split at 500 rows or 256 KB. Include only the selected shortcode. Omit payer names, phone numbers and free-text descriptions.

```csv
shortcode,code,date,type,amount_kes,reference
123460,SAMPLE001,2026-03-11T14:45:00+03:00,Payment,1250.50,INV001
123460,SAMPLE002,2026-03-11,Fee,-5.00,
```

Use ISO dates or timestamps. Times without an offset are Kenya local time. Use positive amounts for completed incoming Payment rows. A Till payment can have a blank reference. Finance reviews it unless a cashier matches the verified receipt at checkout. Use signed amounts for Fee, Transfer, Reversal or Other. Keep codes and references as text. Leave an unknown reference empty. Only normalized rows are stored in history. Fix a rejected file and import it again. A failed validation applies no rows. The failed run retains the selected period and safe line diagnostics.

## Review results

Open **Reconciliation history** or search for **Weft Reconciliation**. Filter by company, M-Pesa account, environment, source or status. Open a run to see who ran it and expand a row for its transaction and possible Payment Entry. Counts reflect the run at that time. Use **Transactions** on the M-Pesa account for current verification status by code.

Weft records a receipt code once per account and environment. For an unverified payment, use **Verify transaction**. Compare any conflicts with the original receipt and check whether someone already recorded a Payment Entry.

A statement alone can’t verify a payment. A separate Safaricom sync can confirm a direct payment when the receiving number, completion status, KES amount, receipt code and reference match. A verified receipt can then enter [posting](posting.md).

Use these counts to check a statement run.

| Count | What it includes |
| --- | --- |
| Imported rows | New payments and new activity such as fees, transfers or reversals. |
| New payments | Only new customer payments in the register. |
| Rows skipped | Repeated transactions and conflicts. An exact repeat of a fee or transfer stays in history without a new exception. |
| Rows rejected | All nonblank data lines discarded when a file within the size limit fails validation. Use one record per line. |

Inspect each conflict against the original record. Other valid rows still import. A conflicting report never overwrites the original payment.

## Configure a connected sandbox

1. To fetch payments automatically, ask Safaricom to enable **Pull Transactions** for the collection number and Daraja app. Use a separate sandbox site with invented data.
2. Save the sandbox key and secret, validate credentials and check the generated public HTTPS C2B confirmation URL. OAuth success alone does not establish Pull access.
3. If enrollment is needed, choose **Register for Pull Transactions**. Supply the nominated mobile number associated with the organization. Weft sends it with the shortcode and confirmation URL. Check an uncertain outcome with Safaricom before another attempt. Pull enrollment and C2B URL registration are separate.
4. Choose **Sync now** to query the saved M-Pesa account. Open the run and check its status, period in Kenya time and activity. A successful empty result is distinct from a failed query. An already enrolled shortcode can use this action directly.
5. Set **Statement matching** to Daily, enable **Sync payments automatically**, select 5, 15, 30 or 60 minutes and save. Manual import disables scheduled pulls. The site needs a running Frappe scheduler and default queue worker. The five-minute dispatcher checks which enabled M-Pesa accounts are due. Production pulls require a [provisioned account](v1.md).

The first sync of each day in Kenya checks the past 48 hours. Subsequent pulls overlap the last successful end by 15 minutes. After a failed sync, Weft starts again from the last successful one. Check history for gaps after downtime. Pulls allow 500 rows, 21 requests including the terminal empty page and 64 KiB per response. Incomplete pulls are discarded. Use statements if a window exceeds these limits.

## Review a day

Open **Weft → Daily Reconciliation** as an Accounts Manager. Select the M-Pesa account and Kenya date. **Reconciliation history** shows what each import found. **Refresh** recalculates the current day.

1. Check **Needs review**. Open a missing receipt for verification. For a missing statement, check the date range and import the missing activity. Compare different amounts and ambiguous matches with the original evidence.
2. Follow **Verify STK** for an unresolved phone prompt. If finance already entered the payment, use [Match Payment Entry](../product/finance-operations.md#match-an-existing-payment-entry). A reported payment cannot settle a sale.
3. Check provisional dates. Weft uses the first observation in Kenya time when it has neither a statement date nor a confirmed provider date. A later statement may move the payment to another day. Check both days.
4. If your company uses sign-off, choose **Review and sign** and submit for approval. Resolve outstanding items first unless your workflow permits exceptions. Explain any remaining differences. Signing leaves unresolved receipts out of the available funds.

An identical import leaves the review intact. Changed activity shows **Review required**. Sign again before posting an operation that requires that day. Previous approvals remain available for unchanged proposals. Use [Finance Operations](../product/finance-operations.md) for pending reviews.

For example, the sample import above reports KES 1,250.50. The invoice stays unchanged until finance verifies and posts the payment. A KES 5 charge affects the collection ledger separately. See [Record transfers and charges](../product/settlements.md).
