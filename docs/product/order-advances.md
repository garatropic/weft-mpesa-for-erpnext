# Collect a Sales Order deposit

Use a submitted KES **Sales Order** with an unbilled balance. Collect invoiced amounts from the Sales Invoice. A deposit does not require a payment plan.

1. Ask a System Manager to enable **Sales Order** on **Weft Payment Access** for the user, company and activated sandbox account. Leave **Profile** blank. Enable viewing and sending prompts. Existing invoice grants need explicit order access.
2. Choose **STK Push**. Check the account and **View breakdown**. Enter the agreed **Amount (KES)** or choose **Use maximum amount**. Full payment policies fix the amount.
3. Enter the authorized sandbox **Payer mobile number** and choose **Send prompt**. The customer approves on their phone. Check **STK history** or **Check payment status** before trying again.

If the phone number or amount is rejected, correct it in the open dialog. If you lose the connection, check **STK history** before retrying. An unanswered prompt may still reach the customer.

For a KES 100,000 order with KES 40,000 invoiced and KES 10,000 in unapplied advances, up to KES 50,000 remains. A verified KES 20,000 deposit leaves KES 30,000 available even while awaiting approval. Posting creates one **Payment Entry** against the order. It does not settle another invoice or recognize revenue. Apply the advance when invoicing in ERPNext.

## Finance review

**Weft Company Settings → Sales Order advance posting** and **Sales Order advance approval** override the inherited rules. Leave them blank to inherit. Use **Review first** for manual decisions in **Weft Posting**.

If billing reduces the available advance to KES 15,000 before posting, review a split of KES 15,000 to the order and KES 5,000 to customer credit. Check the revised amounts before approving. When several verified deposits are waiting, Weft gives earlier requests priority. For example, if two KES 20,000 deposits are waiting and billing leaves KES 10,000 available, the first proposal allocates KES 10,000 to the order and KES 10,000 to customer credit. The second proposes KES 20,000 in customer credit. Both require approval. Each independent stage needs a different reviewer.

A cancelled order cannot receive an advance. Investigate held or declined deposits before collecting again. A mixed invoice containing several orders can prevent a safe calculation.

See [account setup](paybill-setup.md) and the [v1 collection API](../api/README.md#sales-order-deposits).
