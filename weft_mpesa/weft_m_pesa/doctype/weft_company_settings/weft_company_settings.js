frappe.ui.form.on("Weft Company Settings", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.posting_template || !frappe.model.can_create("Workflow")) return;
		frm.add_custom_button(__("Preview posting workflow"), () => {
			if (frm.is_dirty()) return frappe.msgprint(__("Save the company settings before previewing a workflow."));
			frappe.prompt([{fieldname: "independent", fieldtype: "Check", label: __("Require a separate maker and checker")}], async values => {
				const args = {name: frm.doc.name, independent: values.independent || 0};
				const {message} = await frappe.call({method: "weft_mpesa.posting_workflow.preview", type: "POST", args});
				const steps = message.map(step => [step.state, step.action, step.allowed, step.next_state]
					.map(value => frappe.utils.escape_html(value)).join(" → ")).join("<br>");
				frappe.confirm(steps + "<br>" + __("Adopt for new review-first payments? Keep the template inactive site-wide."), async () => {
					const result = await frappe.call({method: "weft_mpesa.posting_workflow.adopt", type: "POST", args, freeze: true});
					await frm.reload_doc();
					frappe.set_route("Form", "Workflow", result.message);
				});
			}, __("Review-first posting"), __("Preview"));
		});
	},
});
