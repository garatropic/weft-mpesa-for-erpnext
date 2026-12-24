// Daily Reconciliation Desk page: review statement vs verified receipts, cash pool and sign-off/settlement proposals.
frappe.pages["weft-daily-reconciliation"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Daily Reconciliation"),
		single_column: true,
	});
	const body = $("<div class='p-3'>").appendTo(page.main);
	const fields = {};
	const refresh = frappe.utils.debounce(() => load(), 250);
	let sequence = 0,
		initializing = false;
	for (const [fieldname, label, options] of [
		["company", "Company", "Company"],
		["account", "M-Pesa account", "Weft M-Pesa Account"],
		["day", "Kenya date"],
	]) {
		fields[fieldname] = page.add_field({
			fieldname,
			label: __(label),
			fieldtype: options ? "Link" : "Date",
			options,
			change: () => {
				if (initializing) return;
				if (fieldname === "company" && fields.account?.get_value()) fields.account.set_value("");
				refresh();
			},
		});
	}
	fields.account.get_query = () => ({
		filters: fields.company.get_value() ? { company: fields.company.get_value() } : {},
	});
	const call = async (method, args) =>
		(await frappe.call({ method: "weft_mpesa.finance.daily.views." + method, type: "POST", args }))
			.message;
	const kes = (value) => format_currency(value || 0, "KES", 2);
	function button(parent, label, action) {
		return $("<button type='button' class='btn btn-default btn-sm mr-2 mb-2'>")
			.text(__(label))
			.on("click", action)
			.appendTo(parent);
	}
	async function load(initialAccount, initialDay) {
		const current = ++sequence;
		const account = initialAccount || fields.account.get_value() || fields.account.value,
			day = initialDay || fields.day.get_value() || fields.day.value;
		body.empty();
		if (!account || !day)
			return body.text(__("Select an M-Pesa account and date to review activity."));
		body.text(__("Loading…"));
		let data;
		try {
			data = await call("day_view", { account, day });
		} catch {
			if (current === sequence)
				body.text(__("Could not load this day. Check your account access and refresh."));
			return;
		}
		if (current !== sequence) return;
		if (fields.company.get_value() && data.company !== fields.company.get_value())
			return body.text(__("Choose an account for this company."));
		body.empty();
		$("<h4>").text([data.company, data.shortcode, data.day].join(" · ")).appendTo(body);
		$("<p>")
			.text(__("Sign-off") + " · " + __(data.review_policy) + " · " + __(data.signoff))
			.appendTo(body);
		const metrics = $("<div class='row mb-3'>").appendTo(body);
		for (const [label, value] of [
			["Matched", kes(data.totals.Matched)],
			["Needs review", data.exceptions],
			["Fees", kes(data.totals.Fee)],
			["Transfers", kes(data.totals.Transfer)],
			[
				Number(data.balance) < 0 ? "Uncovered withdrawals" : "Available across days",
				kes(Math.abs(Number(data.balance))),
			],
		]) {
			const cell = $("<div class='col-6 col-md mb-2'>").appendTo(metrics);
			$("<div class='text-muted'>").text(__(label)).appendTo(cell);
			$("<strong>").text(value).appendTo(cell);
		}
		if (data.signoff === "Review required")
			$("<p class='text-warning'>")
				.text(__("Activity changed since the last review. Check the differences and sign again."))
				.appendTo(body);
		if (data.provisional)
			$("<p>")
				.text(
					__("{0} provisional dates. These may change when evidence arrives.", [data.provisional]),
				)
				.appendTo(body);
		if (data.changes.length)
			$("<p>")
				.text(__("Changed codes") + " · " + data.changes.slice(0, 20).join(", "))
				.appendTo(body);
		for (const [category, count] of Object.entries(data.counts)) {
			if (!["Matched", "Fee", "Transfer"].includes(category))
				$("<p>")
					.text(__(category) + " · " + count + " · " + kes(data.totals[category]))
					.appendTo(body);
		}
		const actions = $("<div class='mb-3'>").appendTo(body);
		if (!data.can_sign && data.exceptions && ["Not signed", "Review required"].includes(data.signoff))
			$("<p>").text(__("Resolve the differences before requesting sign-off.")).appendTo(body);
		if (data.can_sign) button(actions, "Review and sign", () => proposal(data, "daily"));
		if (data.candidates.some((r) => r.kind === "Transfer"))
			button(actions, "Prepare settlement", () => proposal(data, "settlement"));
		if (data.candidates.some((r) => r.kind === "Fee" && !r.claimed && r.day === day))
			button(actions, "Review fees", () => proposal(data, "fees"));
		if (data.can_open) button(actions, "Opening balance", () => proposal(data, "opening"));
		button(actions, "Reconciliation history", () =>
			frappe.set_route("List", "Weft Reconciliation", { paybill: account }),
		);
		for (const item of data.work)
			button(actions, __(item.kind) + " · " + __(item.status), () =>
				frappe.set_route("Form", item.kind, item.name),
			);
		if (!data.items.length) {
			$("<p>").text(__("No activity for this date.")).appendTo(body);
			button(body, "Open M-Pesa account", () =>
				frappe.set_route("Form", "Weft M-Pesa Account", account),
			);
			return;
		}
		const issues = data.items.filter((r) => r.action);
		if (issues.length) activity(issues, __("Needs review"), account);
		activity(
			data.items.filter((r) => !r.action),
			__("Other activity"),
			account,
		);
	}
	function activity(rows, title, account) {
		if (!rows.length) return;
		$("<h5>").text(title).appendTo(body);
		const table = $("<table class='table table-hover'>").appendTo(
			$("<div class='table-responsive d-none d-md-block'>").appendTo(body),
		);
		const header = $("<tr>").appendTo($("<thead>").appendTo(table));
		for (const h of ["Code", "Result", "Amount", "Verified", "Difference", "Review"])
			$("<th>").text(__(h)).appendTo(header);
		const list = $("<tbody>").appendTo(table);
		const compact = $("<div class='d-md-none'>").appendTo(body);
		let offset = 0;
		function draw() {
			list.empty();
			compact.empty();
			for (const r of rows.slice(offset, offset + 50)) {
				const tr = $("<tr>").appendTo(list);
				for (const value of [
					r.code,
					__(r.category) + (r.provisional ? " · " + __("Provisional date") : ""),
					kes(r.amount),
					r.receipt_amount ? kes(r.receipt_amount) : "—",
					r.difference != null ? kes(r.difference) : "—",
				])
					$("<td>").text(value).appendTo(tr);
				const cell = $("<td>").appendTo(tr);
				const [kind, name] = r.request
					? ["Weft STK Request", r.request]
					: r.receipt && r.action
						? ["Weft Verified Receipt", r.receipt]
						: r.transaction
							? ["Weft M-Pesa Transaction", r.transaction]
							: ["Weft Reconciliation", r.run];
				const card = $("<div class='border-bottom mb-2'>").appendTo(compact);
				$("<strong class='text-break'>")
					.text(r.code + " · " + kes(r.amount))
					.appendTo(card);
				$("<p class='mb-1'>")
					.text(__(r.category) + (r.provisional ? " · " + __("Provisional date") : ""))
					.appendTo(card);
				if (r.receipt_amount)
					$("<p class='mb-1'>")
						.text(__("Verified") + " · " + kes(r.receipt_amount))
						.appendTo(card);
				if (r.difference != null && Number(r.difference))
					$("<p>").text(__("Difference") + " · " + kes(r.difference)).appendTo(card);
				if (name)
					for (const parent of [cell, card])
						button(parent, r.action || "View", () => {
							if (r.action === "Verify transaction") {
								frappe.weft_verification = { account, code: r.code, amount: r.amount };
								return frappe.set_route("Form", "Weft M-Pesa Account", account);
							}
							if (r.action === "Check statement")
								return frappe.set_route("Form", "Weft M-Pesa Account", account);
							return frappe.set_route("Form", kind, name);
						});
			}
			nav.empty();
			if (offset)
				button(nav, "Previous", () => {
					offset -= 50;
					draw();
				});
			if (offset + 50 < rows.length)
				button(nav, "Next", () => {
					offset += 50;
					draw();
				});
		}
		const nav = $("<div>").appendTo(body);
		draw();
	}
	function proposal(data, operation) {
		const inputs = [];
		const lines = data.candidates.filter(
			(r) =>
				r.kind !== "Transfer" &&
				(operation === "settlement" || (r.kind === "Fee" && !r.claimed && r.day === data.day)),
		);
		const link = (fieldname, label, options, value) =>
			inputs.push({
				fieldname,
				label: __(label),
				fieldtype: "Link",
				options,
				default: value,
				reqd: 1,
			});
		const select = (fieldname, label, options) =>
			inputs.push({
				fieldname,
				label: __(label),
				fieldtype: "Select",
				options,
				default: options[0],
				reqd: 1,
			});
		if (operation === "opening") {
			inputs.push({
				fieldname: "amount",
				label: __("Previous closing balance (KES, two decimals)"),
				fieldtype: "Data",
				reqd: 1,
			});
			link("proof", "Private evidence attached to the account", "File");
		}
		if (operation === "fees") {
			link("ledger", "Expense account", "Account", data.expense);
			link("cost_center", "Cost center", "Cost Center", data.center);
		}
		if (operation === "settlement") {
			if (!data.banks.length)
				return frappe.msgprint(__("Configure a settlement bank on the M-Pesa account."));
			select(
				"transfer",
				"Outgoing transfer",
				data.candidates.filter((r) => r.kind === "Transfer").map((r) => r.code),
			);
			select("ledger", "Destination bank", data.banks);
		}
		if (["fees", "settlement"].includes(operation)) {
			inputs.push({
				fieldname: "lines",
				fieldtype: "Table",
				label: __("Source lines"),
				cannot_add_rows: true,
				cannot_delete_rows: true,
				in_place_edit: true,
				fields: [
					{ fieldname: "include", fieldtype: "Check", label: __("Include"), in_list_view: 1 },
					...["day", "code", "kind", "amount"].map((fieldname) => ({
						fieldname,
						label: __(frappe.model.unscrub(fieldname)),
						fieldtype: "Data",
						read_only: 1,
						in_list_view: 1,
					})),
				],
				data: lines.map((r) => ({
					include: Number(r.day === data.day),
					day: r.day,
					code: r.code,
					kind: r.kind,
					amount: r.amount,
				})),
			});
			inputs.push({ fieldname: "totals", fieldtype: "HTML" });
		}
		inputs.push({
			fieldname: "reason",
			label: __("Explanation"),
			fieldtype: "Small Text",
			reqd: operation === "daily" && data.exceptions > 0,
		});
		const key = frappe.utils.get_random(24);
		const dialog = new frappe.ui.Dialog({
			title: __(data.types[operation]),
			fields: inputs,
			size: "large",
			primary_action_label: __("Submit for approval"),
			async primary_action(values) {
				if (values.lines) {
					const codes = (kind) =>
						values.lines.filter((r) => r.include && r.kind === kind).map((r) => r.code);
					if (operation === "fees") values.codes = codes("Fee");
					else Object.assign(values, { receipts: codes("Payment"), deductions: codes("Fee") });
					delete values.lines;
				}
				const result = await call("submit", {
					operation,
					account: data.account,
					day: data.day,
					revision: data.revision,
					key,
					data: values,
				});
				dialog.hide();
				frappe.set_route("Form", data.types[operation], result.request_id);
			},
		});
		if (dialog.fields_dict.lines) {
			const recalc = () => {
				const selected = dialog.fields_dict.lines.grid.get_data().filter((r) => r.include);
				const total = (kind) =>
					selected.filter((r) => r.kind === kind).reduce((n, r) => n + Number(r.amount), 0);
				const fee = total("Fee"),
					gross = total("Payment");
				const code = dialog.get_value("transfer");
				const transfer = data.candidates.find((r) => r.kind === "Transfer" && (!code || r.code === code));
				dialog.fields_dict.totals.$wrapper.text(
					operation === "fees"
						? __("Expense: {0}", [kes(-fee)])
						: __("Selected gross {0} · Fees {1} · Net {2} · Transfer {3} · Remaining pool {4}", [
								kes(gross),
								kes(-fee),
								kes(gross + fee),
								kes(-Number(transfer?.amount)),
								kes(data.balance),
							]),
				);
			};
			dialog.$wrapper.on("change", () => setTimeout(recalc, 0));
			dialog.on_page_show = recalc;
			recalc();
		}
		dialog.show();
	}
	page.set_secondary_action(__("Refresh"), () => load());
	page.add_inner_button(__("Finance Operations"), () => frappe.set_route("weft-finance"));
	wrapper.refresh_daily = async () => {
		initializing = true;
		const route = frappe.get_route();
		if (route[1]) await fields.account.set_value(route[1]);
		if (route[2] || !fields.day.get_value())
			await fields.day.set_value(
				route[2] ||
					new Intl.DateTimeFormat("sv-SE", { timeZone: "Africa/Nairobi" }).format(new Date()),
			);
		initializing = false;
		await load(route[1], route[2] || fields.day.get_value());
	};
};
frappe.pages["weft-daily-reconciliation"].on_page_show = (wrapper) => wrapper.refresh_daily();
