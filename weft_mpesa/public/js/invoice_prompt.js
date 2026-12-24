// Desk STK Push prompt and status check actions on submitted KES Sales Invoices (non-POS).
frappe.ui.form.on("Sales Invoice", {
	async refresh(frm) {
		const doc = frm.doc;
		if (doc.docstatus !== 1 || doc.is_return || doc.currency !== "KES" || doc.is_pos) return;
		if (!frappe.user.has_role("Accounts Manager") && frappe.session.user !== "Administrator") return;
		const invoice = doc.name;
		frm.add_custom_button(__("STK history"), () => frappe.set_route("List", "Weft STK Request", { invoice }));
		if (doc.outstanding_amount <= 0) return;
		const { message } = await frappe.call({
			method: "weft_mpesa.invoice_prompt.options",
			args: { invoice },
			type: "POST",
		});
		if (!message || frm.doc.name !== invoice) return;
		const { accounts, latest } = message;
		if (latest) {
			if (
				["Pending", "Reported failure", "Reported cancellation", "Needs reconciliation"].includes(
					latest.status,
				)
			) {
				frm.add_custom_button(__("Check payment status"), async () => {
					await frappe.call({
						method: "weft_mpesa.stk_recovery.check_status",
						type: "POST",
						args: { name: latest.name },
						freeze: true,
					});
					await frm.reload_doc();
				});
			}
			frm.add_custom_button(__("STK · {0}", [__(latest.status)]), () =>
				frappe.set_route("Form", "Weft STK Request", latest.name),
			);
			if (!["Rejected", "Failed", "Paid", "Cancelled", "Verified"].includes(latest.status)) return;
		}
		if (!accounts?.length || Number(message.available) < 1) return;
		const preferred =
			accounts.find((a) => a.name === message.default) || (accounts.length === 1 ? accounts[0] : null);
		frm.add_custom_button(__("STK Push"), () => {
			const dialog = new frappe.ui.Dialog({
				title: __("Request M-Pesa payment · {0}", [message.environment]),
				fields: [
					{
						fieldname: "account",
						fieldtype: "Select",
						label: __("M-Pesa account"),
						reqd: 1,
						default: preferred?.name,
						options: [
							{ label: __("Choose an account"), value: "" },
							...accounts.map((a) => ({ label: __(a.account_type) + " · " + a.shortcode, value: a.name })),
						],
					},
					{
						fieldname: "amount",
						fieldtype: "Int",
						label: __("Amount (KES)"),
						default: Math.floor(Number(message.available)),
						reqd: 1,
					},
					{
						fieldname: "phone",
						fieldtype: "Data",
						label: __("Payer mobile number"),
						reqd: 1,
						description: __("Use an authorized number. Never enter a PIN."),
					},
				],
				primary_action_label: __("Send prompt"),
				secondary_action_label: __("Cancel"),
				secondary_action: () => dialog.hide(),
				async primary_action(values) {
					if (!accounts.some((a) => a.name === values.account))
						return frappe.msgprint(__("Choose an M-Pesa account."));
					if (values.amount <= 0 || values.amount > Number(message.available))
						return frappe.msgprint(__("Enter a positive amount within the outstanding balance."));
					dialog.disable_primary_action();
					try {
						const { message: request } = await frappe.call({
							method: "weft_mpesa.invoice_prompt.send",
							args: { invoice, ...values },
							type: "POST",
							freeze: true,
						});
						if (request) {
							dialog.hide();
							await frm.reload_doc();
							frappe.show_alert({
								message: __("Request saved. Check the status on this invoice."),
								indicator: "blue",
							});
						}
					} finally {
						dialog.enable_primary_action();
					}
				},
			});
			dialog.show();
		});
	},
});
