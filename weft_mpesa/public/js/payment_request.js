frappe.ui.form.on("Payment Request", {
	refresh(frm) {
		const doc = frm.doc;
		if (
			doc.docstatus !== 1 ||
			doc.payment_request_type !== "Inward" ||
			doc.reference_doctype !== "Sales Invoice" ||
			doc.currency !== "KES" ||
			!frappe.user.has_role("Accounts Manager")
		)
			return;
		async function manage(action, args = {}) {
			const { message: url } = await frappe.call({
				method: "weft_mpesa.payment_links.manage",
				type: "POST",
				args: { request: doc.name, action, ...args },
			});
			if (url) frappe.utils.copy_to_clipboard(url);
			frappe.show_alert({
				message: url ? __("Payment link copied") : __("Link revoked"),
				indicator: "green",
			});
		}
		const group = __("M-Pesa");
		if (doc.outstanding_amount > 0)
			frm.add_custom_button(
				__("Create or replace link"),
				() =>
					frappe.prompt(
						[
							{
								fieldname: "account",
								label: __("M-Pesa account"),
								fieldtype: "Link",
								options: "Weft M-Pesa Account",
								reqd: 1,
								get_query: () => ({ filters: { company: doc.company } }),
							},
							{
								fieldname: "days",
								label: __("Lifetime in days (blank for company default)"),
								fieldtype: "Int",
							},
						],
						(values) =>
							frappe.confirm(__("Replace any existing link and send configured invitations?"), () =>
								manage("replace", values),
							),
					),
				group,
			);
		frm.add_custom_button(__("Copy Payment Link"), () => manage("copy"), group);
		frm.add_custom_button(
			__("Revoke link"),
			() => frappe.confirm(__("Stop new payments through this link?"), () => manage("revoke")),
			group,
		);
	},
});
