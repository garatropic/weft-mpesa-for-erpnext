// Desk form actions and reviewed-line evidence table for Weft Daily Review, Settlement, Fee Proposal and Opening Balance.
(() => {
	if (frappe.weft_daily_forms) return;
	frappe.weft_daily_forms = true;
	function evidence(frm) {
		const record = JSON.parse(frm.doc.baseline);
		const source = record.items || record.lines || [];
		const area = frm.fields_dict.baseline.$wrapper.empty();
		if (!source.length) return;
		if (record.net)
			$("<p>")
				.text(
					__(
						"Selected gross {0} · Fees {1} · Net {2} · Remaining pool {3}",
						[record.gross, record.deductions, record.net, record.retained].map((n) =>
							format_currency(n, "KES", 2),
						),
					),
				)
				.appendTo(area);
		const details = $("<details>").appendTo(area);
		$("<summary>")
			.text(__("Reviewed lines ({0})", [source.length]))
			.appendTo(details);
		const table = $("<table class='table table-sm'>").appendTo(
			$("<div class='table-responsive'>").appendTo(details),
		);
		const head = $("<tr>").appendTo(table);
		for (const title of ["Day", "Code", "Result", "KES", "Evidence"])
			$("<th>").text(__(title)).appendTo(head);
		for (const row of source) {
			const tr = $("<tr>").appendTo(table);
			for (const text of [row.day, row.code, __(row.category), row.amount])
				$("<td>").text(text).appendTo(tr);
			const cell = $("<td>").appendTo(tr);
			if (row.run)
				$("<button type='button' class='btn btn-link p-0'>")
					.text(__("Statement row {0}", [row.row]))
					.on("click", () => frappe.set_route("Form", "Weft Reconciliation", row.run))
					.appendTo(cell);
		}
	}
	const types = {
		daily: "Weft Daily Review",
		settlement: "Weft Settlement",
		fees: "Weft Fee Proposal",
		opening: "Weft Opening Balance",
	};
	for (const [operation, kind] of Object.entries(types)) {
		frappe.ui.form.on(kind, {
			async refresh(frm) {
				if (frm.is_new()) return;
				evidence(frm);
				const args = { operation, name: frm.doc.name };
				const call = (method, extra = {}) =>
					frappe.call({
						method: "weft_mpesa.finance.daily.views." + method,
						type: "POST",
						args: { ...args, ...extra },
					});
				const { message } = await call("state");
				frm.add_custom_button(__("Daily Reconciliation"), () =>
					frappe.set_route("weft-daily-reconciliation", frm.doc.account, frm.doc.day),
				);
				if (message.warning) frm.set_intro(__(message.warning), "red");
				if (message.bank) {
					frm.set_intro(
						__(message.bank.state) +
							" · " +
							__("Outstanding") +
							" " +
							format_currency(message.bank.outstanding, "KES", 2),
					);
					for (const name of message.bank.transactions)
						frm.add_custom_button(
							name,
							() => frappe.set_route("Form", "Bank Transaction", name),
							__("Bank transactions"),
						);
				}
				for (const action of message.actions) {
					const label =
						action === "Approve" && message.auto_post ? __("Approve and post") : __(action);
					frm.add_custom_button(label, async () => {
						await call("transition", { action, revision: frm.doc.revision });
						await frm.reload_doc();
					});
				}
			},
		});
	}
})();
