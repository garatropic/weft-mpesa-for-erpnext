frappe.pages["weft-finance"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Finance Operations"),
		single_column: true,
	});
	const filters = {};
	const body = $("<div class='p-3'>").appendTo(page.main);
	const pages = [{}];
	let offset = 0,
		sequence = 0;
	const field = (fieldname, label, fieldtype, options) => {
		filters[fieldname] = page.add_field({
			fieldname,
			label: __(label),
			fieldtype,
			options,
			change: () => load(0),
		});
	};
	field("company", "Company", "Link", "Company");
	field("account", "Account", "Link", "Weft M-Pesa Account");
	field("operation", "Operation", "Select", "\nmatching\nreallocation\nrefund\nreversal\ndaily\nopening\nsettlement\nfees");
	field(
		"status",
		"Status",
		"Select",
		"\nNeeds review\nMatch review\nPosted\nAwaiting approval\nApproved\nExecuting\nAwaiting verification\nAwaiting correction\nFailed\nVerified\nAccounting retry\nCompleted\nDeclined\nCancelled\nResolved",
	);
	field("since", "Since", "Date");
	field("search", "Receipt code or Payment Entry", "Data");
	async function load(start) {
		const current = ++sequence;
		const args = {
			filters: Object.fromEntries(Object.entries(filters).map(([k, v]) => [k, v.get_value()])),
			offsets: pages[start],
		};
		body.empty().text(__("Loading…"));
		const { message: rows } = await frappe.call({
			method: "weft_mpesa.finance.desk.queue",
			type: "POST",
			args,
		});
		if (current !== sequence) return;
		offset = start;
		const next = { ...pages[start] };
		for (const { operation } of rows.slice(0, 25)) next[operation] = (next[operation] || 0) + 1;
		pages.splice(start + 1, pages.length, next);
		body.empty();
		if (!rows.length)
			$("<p>")
				.text(__("No matching work. Search a receipt code to find posted payments."))
				.appendTo(body);
		else {
			const table = $("<table class='table table-hover'>").appendTo(
				$("<div class='table-responsive'>").appendTo(body),
			);
			const head = $("<tr>").appendTo($("<thead>").appendTo(table));
			for (const title of [
				"Operation",
				"Payment or day",
				"Customer or account",
				"KES",
				"Status",
				"Next action",
				"Company",
			])
				$("<th>").text(__(title)).appendTo(head);
			const list = $("<tbody>").appendTo(table);
			for (const row of rows.slice(0, 25)) {
				const tr = $("<tr>").appendTo(list);
				$("<button class='btn btn-xs btn-default'>")
					.text(__(row.kind))
					.on("click", () => frappe.set_route("Form", row.kind, row.name))
					.appendTo($("<td>").appendTo(tr));
				for (const value of [
					row.transaction_id || row.source_entry || row.name,
					row.customer,
					row.amount_kes,
					row.status,
					row.next_action,
					row.company,
				])
					$("<td>")
						.text(value || "—")
						.appendTo(tr);
			}
		}
		if (start)
			$("<button class='btn btn-default'>")
				.text(__("Previous"))
				.on("click", () => load(start - 1))
				.appendTo(body);
		if (rows.length > 25)
			$("<button class='btn btn-default'>")
				.text(__("Next"))
				.on("click", () => load(start + 1))
				.appendTo(body);
	}
	page.set_primary_action(__("Find payment"), () => frappe.set_route("List", "Weft Verified Receipt"));
	page.add_inner_button(__("Report reversal"), () =>
		frappe.require("/assets/weft_mpesa/js/finance.js", () => frappe.weft_finance.reversal({})),
	);
	page.set_secondary_action(__("Refresh"), () => load(offset));
	wrapper.refresh_finance = () => load(0);
};
frappe.pages["weft-finance"].on_page_show = (wrapper) => wrapper.refresh_finance();
