frappe.ui.form.on("Weft Posting", {
	async refresh(frm) {
		frm.set_intro();
		if (frm.doc.status === "Needs review") {
			frm.set_intro(
				__("Posting is on hold. Review the notes and the verified receipt before retrying."),
				"orange",
			);
		}
		if (frm.doc.status !== "Awaiting approval") return;
		const { name, modified } = frm.doc;
		const { message } = await frappe.call({
			method: "weft_mpesa.posting.actions",
			type: "POST",
			args: { name },
		});
		if (frm.doc.name !== name || frm.doc.modified !== modified) return;
		if (!message?.length) {
			frm.set_intro(__("Waiting for another authorized reviewer."), "blue");
			return;
		}
		for (const action of message) {
			frm.add_custom_button(frappe.utils.escape_html(__(action)), () =>
				frappe.confirm(
					__("Confirm “{0}” for this allocation? Final approval submits a Payment Entry.", [
						frappe.utils.escape_html(action),
					]),
					async () => {
						await frappe.call({
							method: "weft_mpesa.posting.decide",
							type: "POST",
							args: { name, action, modified },
							freeze: true,
						});
						const previous = frm.doc.workflow_state;
						await frm.reload_doc();
						if (
							frm.doc.status === "Awaiting approval" &&
							(frm.doc.workflow_state === previous || frm.doc.workflow_state === "Weft Proposed")
						) {
							frappe.msgprint(
								__("The proposed allocation changed. Check the updated amounts before approving again."),
							);
						}
					},
				),
			);
		}
	},
});

frappe.ui.form.on("Weft Posting", {
	refresh(frm) {
		const { name, modified, company, status } = frm.doc;
		if (!["Needs review", "Upgrade review", "Retry scheduled", "Ready"].includes(status)) return;
		frm.add_custom_button(__("Retry posting"), async () => {
			await frappe.call({
				method: "weft_mpesa.posting.prepare",
				type: "POST",
				args: { receipt: name },
				freeze: true,
			});
			await frm.reload_doc();
		});
		if (status === "Needs review" && !frm.doc.sales_order)
			frm.add_custom_button(__("Propose invoice"), () =>
				frappe.prompt(
					[
						{
							fieldtype: "Link",
							fieldname: "invoice",
							label: __("Sales Invoice"),
							options: "Sales Invoice",
							reqd: 1,
							get_query: () => ({
								filters: { company, docstatus: 1, is_pos: 0, currency: "KES", outstanding_amount: [">", 0] },
							}),
						},
					],
					async ({ invoice }) => {
						await frappe.call({
							method: "weft_mpesa.recovery.propose",
							type: "POST",
							args: { receipt: name, invoice, modified },
							freeze: true,
						});
						await frm.reload_doc();
					},
					__("Review unmatched payment"),
				),
			);
	},
});
