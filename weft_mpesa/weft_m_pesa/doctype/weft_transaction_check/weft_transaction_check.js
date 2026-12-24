frappe.ui.form.on("Weft Transaction Check", {
	refresh(frm) {
		clearTimeout(frm.statusTimer);
		const messages = {
			Pending: __("Waiting for Safaricom. Refreshing this record does not send another query."),
			Matched: __("The reported receipt, M-Pesa account, KES amount and reference match. Confirm independently before posting."),
			Conflict: __("Conflicting details. Reconcile with the M-Pesa statement before taking action."),
			"Needs review": __("Completion reported. Some details needed for comparison are missing. Check the statement."),
			Inconclusive: __("Insufficient evidence of a completed payment. Check the statement."),
			"Timed out": __("The lookup timed out. Check the statement before submitting another query."),
			"Query failed": __("Safaricom could not confirm this receipt. Check the receipt number and operator access."),
			Rejected: __("Query rejected. Check the shortcode, operator permissions and sandbox credentials."),
			Unknown: __("Request outcome unknown. Check with Safaricom before retrying."),
		};
		frm.set_intro(messages[frm.doc.status] || __("Status unavailable."), frm.doc.status === "Matched" ? "blue" : "orange");
		if (frm.doc.status !== "Pending") return;
		if (frm.pollName !== frm.doc.name) {
			frm.pollName = frm.doc.name;
			frm.pollCount = 0;
		}
		frm.add_custom_button(__("Refresh result"), () => frm.reload_doc());
		if (++frm.pollCount <= 12) {
			const name = frm.doc.name;
			frm.statusTimer = setTimeout(() => {
				const [view, doctype, current] = frappe.get_route();
				if (view === "Form" && doctype === frm.doctype && current === name && frm.doc.name === name) frm.reload_doc();
			}, 5000);
		}
	},
});
