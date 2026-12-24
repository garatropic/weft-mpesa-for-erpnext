// Desk form controls for Weft STK Request: status guidance, manual status checks and source navigation.
frappe.ui.form.on("Weft STK Request", {
	refresh(frm) {
		if (
			frm.doc.checkout &&
			frm.doc.merchant &&
			["Pending", "Reported cancellation", "Reported failure", "Needs reconciliation"].includes(
				frm.doc.status,
			)
		) {
			frm.add_custom_button(__("Check Status"), async () => {
				await frappe.call({
					method: "weft_mpesa.stk_recovery.check_status",
					args: { name: frm.doc.name },
					type: "POST",
					freeze: true,
				});
				await frm.reload_doc();
			});
		}
		const help = {
			Failed: __("The provider confirmed failure. Review the invoice before starting a new request."),
			"Needs reconciliation": __(
				"Status checks were inconclusive. Compare the request with independent payment evidence.",
			),
			Rejected: __(
				"The request was rejected. Check the provider result, account type, business shortcode and callback URL before trying again.",
			),
			Pending: __("Safaricom accepted the prompt. Wait for the customer response and reload this request."),
			Unconfirmed: __(
				"No reliable acknowledgment was received. Check with Safaricom before any further request.",
			),
			Reported: __("A payment was reported. Verify the receipt before treating the invoice as paid."),
			"Reported cancellation": __("The callback reports a cancellation. Confirm the outcome with Safaricom."),
			"Reported failure": __("The callback reports a failure. Confirm the outcome with Safaricom."),
			Conflict: __("The reported details disagree with this request. Finance review is required."),
		};
		if (help[frm.doc.status])
			frm.set_intro(help[frm.doc.status], frm.doc.status === "Pending" ? "blue" : "orange");
		const [targetKind, targetName, targetLabel] = frm.doc.sales_order
			? ["Sales Order", frm.doc.sales_order, __("Open Sales Order")]
			: frm.doc.pos_invoice
				? ["POS Invoice", frm.doc.pos_invoice, __("Open POS Invoice")]
				: frm.doc.invoice
					? ["Sales Invoice", frm.doc.invoice, __("Open invoice")]
					: [null, null, null];
		if (targetKind && targetName)
			frm.add_custom_button(targetLabel, () => frappe.set_route("Form", targetKind, targetName));
		if (frm.doc.transaction_id)
			frm.add_custom_button(__("Find payment"), () =>
				frappe.set_route("List", "Weft M-Pesa Transaction", {
					paybill: frm.doc.account,
					transaction_id: frm.doc.transaction_id,
				}),
			);
	},
});
