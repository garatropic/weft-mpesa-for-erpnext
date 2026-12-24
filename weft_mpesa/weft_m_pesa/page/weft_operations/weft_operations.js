frappe.pages["weft-operations"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("M-Pesa Operations"),
		single_column: true,
	});
	let start = 0,
		rows = [],
		generation = 0;
	const company = page.add_field({
		fieldname: "company",
		label: __("Company"),
		fieldtype: "Link",
		options: "Company",
		default: frappe.defaults.get_user_default("Company"),
		change: () => {
			start = 0;
			load();
		},
	});
	const root = $('<div class="table-responsive p-3">').appendTo(page.main);
	const call = async (method, args, type = "POST") =>
		(await frappe.call({ method: "weft_mpesa.operations." + method, args, type })).message;
	function button(parent, label, fn) {
		return $('<button class="btn btn-default btn-xs mr-1">').text(label).on("click", fn).appendTo(parent);
	}
	async function load() {
		const id = ++generation;
		root.empty();
		rows = [];
		if (!company.get_value()) return;
		const data = await call("portfolio", { company: company.get_value(), start }, "GET");
		if (id !== generation) return;
		const table = $('<table class="table table-hover">').appendTo(root);
		const header = $("<tr>").appendTo(table);
		for (const label of [
			"Select",
			"Account",
			"Environment",
			"Branch",
			"Last successful pull",
			"Last attempt",
			"Registration",
			"Unresolved",
			"History",
		]) {
			$("<th>").text(__(label)).appendTo(header);
		}
		for (const r of data) {
			const tr = $("<tr>").appendTo(table),
				cell = () => $("<td>").appendTo(tr);
			const check = $('<input type="checkbox">').attr("aria-label", r.shortcode).appendTo(cell());
			rows.push({ name: r.name, check });
			button(cell(), r.shortcode, () => frappe.set_route("Form", "Weft M-Pesa Account", r.name));
			for (const value of [r.environment, r.branch, r.last, r.result, r.registration_status])
				cell().text(value || "—");
			button(cell(), r.exceptions, () =>
				frappe.set_route("List", "Weft M-Pesa Transaction", { paybill: r.name, status: ["!=", "Verified"] }),
			);
			button(cell(), __("History"), () =>
				frappe.set_route("List", "Weft Reconciliation", { paybill: r.name }),
			);
		}
		if (!data.length) root.append($("<p>").text(__("No accounts on this page.")));
		if (start)
			button(root, __("Previous"), () => {
				start -= 25;
				load();
			});
		if (data.length === 25)
			button(root, __("Next"), () => {
				start += 25;
				load();
			});
	}
	async function review(action, settings = {}) {
		const selected = rows.filter((r) => r.check.is(":checked"));
		if (!selected.length) return frappe.msgprint(__("Select accounts first."));
		const plans = [];
		const dialog = new frappe.ui.Dialog({
			title: __("Review selected accounts"),
			fields: [{ fieldname: "preview", fieldtype: "HTML" }],
			primary_action_label: __("Apply to eligible accounts"),
			async primary_action() {
				dialog.disable_primary_action();
				for (const { args, version, status } of plans) {
					try {
						status.text(await call("apply_action", { ...args, version }));
					} catch {
						status.text(__("Check account history before retrying."));
					}
				}
				await load();
			},
		});
		dialog.disable_primary_action();
		dialog.show();
		const box = dialog.fields_dict.preview.$wrapper;
		for (const { name } of selected) {
			const args = {
				name,
				action,
				field: settings.field || "",
				value: settings.value || "",
				reason: settings.reason || "",
				number: settings.number || "",
			};
			let plan;
			try {
				plan = await call("preview", args);
			} catch {
				$("<p>")
					.text(name + " · " + __("Could not load preview"))
					.appendTo(box);
				continue;
			}
			const line = $('<div class="p-2 border-bottom text-break">').appendTo(box);
			$("<strong>")
				.text(plan.shortcode + " · " + plan.environment)
				.appendTo(line);
			plan.detail.forEach((value) => $("<div>").text(value).appendTo(line));
			const status = $("<p>")
				.text(plan.blocked || __("Eligible"))
				.appendTo(line);
			if (!plan.blocked) plans.push({ args, version: plan.version, status });
		}
		if (plans.length) dialog.enable_primary_action();
	}
	page.set_primary_action(__("Refresh"), load);
	for (const [label, action] of [
		["Sync selected", "sync"],
		["Retry failed syncs", "retry"],
		["Register C2B URLs", "register"],
	])
		page.add_action_item(__(label), () => review(action));
	page.add_action_item(__("Enroll for Pull Transactions"), () =>
		frappe.prompt(
			[{ fieldname: "number", label: __("Nominated mobile number"), fieldtype: "Data", reqd: 1 }],
			(v) => review("enroll", v),
		),
	);
	page.add_action_item(__("Change settings"), async () => {
		await frappe.model.with_doctype("Weft M-Pesa Account");
		const fields = [
			"auto_sync",
			"sync_interval",
			"max_kes",
			"partial_payments",
			"overpayments",
			"notifications_email",
			"notifications_sms",
			"notifications_whatsapp",
			"activation_approval",
		];
		const meta = (key) => frappe.meta.get_docfield("Weft M-Pesa Account", key);
		frappe.prompt(
			[
				{
					fieldname: "field",
					fieldtype: "Select",
					label: __("Setting"),
					options: fields.map((value) => ({ value, label: __(meta(value).label) })),
					reqd: 1,
				},
			],
			({ field }) => {
				const m = meta(field);
				frappe.prompt(
					[
						{
							fieldname: "value",
							fieldtype: "Select",
							label: __(m.label),
							options: field === "auto_sync" ? "0\n1" : m.options,
							reqd: 1,
							...(field === "max_kes" ? { fieldtype: "Int" } : {}),
						},
						...(field === "activation_approval"
							? [{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }]
							: []),
					],
					(v) => review("change", { ...v, field, value: String(v.value) }),
				);
			},
		);
	});
	frappe.pages["weft-operations"].wrapper = wrapper;
	wrapper.refresh_accounts = load;
};
frappe.pages["weft-operations"].on_page_show = (w) => w.refresh_accounts();
