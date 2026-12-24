frappe.ui.form.on("Weft Verified Receipt", {
	refresh(frm) {
		frm.add_custom_button(__("Process receipt"), () => frappe.confirm(
			__("Process this receipt? Automatic posting can submit a Payment Entry immediately."), async () => {
			const {message} = await frappe.call({
				method: "weft_mpesa.posting.prepare", type: "POST",
				args: {receipt: frm.doc.name}, freeze: true,
			});
			if (message) frappe.set_route("Form", "Weft Posting", message);
		}));
	},
});
