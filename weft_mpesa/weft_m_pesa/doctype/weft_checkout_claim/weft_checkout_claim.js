frappe.ui.form.on("Weft Checkout Claim", {
	async refresh(frm) {
		if (frm.doc.status !== "Awaiting approval") return;
		const args = { kind: frm.doctype, name: frm.doc.name };
		const prefix = "weft_mpesa.api.v1.approvals.";
		const { message } = await frappe.call({ method: prefix + "get", type: "GET", args });
		for (const action of message.actions) {
			frm.add_custom_button(frappe.utils.escape_html(action), () =>
				frappe.confirm(__("Confirm this checkout decision?"), async () => {
					await frappe.call({
						method: prefix + (message.submissions.includes(action) ? "submit" : "transition"),
						type: "POST",
						args: { ...args, action, revision: message.revision, idempotency_key: crypto.randomUUID() },
					});
					await frm.reload_doc();
				}),
			);
		}
	},
});
