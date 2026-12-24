frappe.pages["weft-analytics"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("M-Pesa Analytics"),
		single_column: true,
	});
	const filters = [
		["company", "Company", "Link", frappe.defaults.get_user_default("Company"), "Company"],
		["account", "Account", "Link", "", "Weft M-Pesa Account"],
		["from_date", "From date", "Date", frappe.datetime.month_start()],
		["to_date", "To date", "Date", frappe.datetime.get_today()],
	].map(([fieldname, label, fieldtype, value, options]) =>
		page.add_field({
			fieldname,
			label: __(label),
			fieldtype,
			options,
			default: value,
			change: () => setTimeout(load, 0),
		}),
	);
	const reports = [
		"M-Pesa Collections Summary",
		"Customer Payment Summary",
		"STK Push Performance",
		"Unallocated Payments",
		"Settlement Summary",
	];
	const root = $('<div class="p-3">').appendTo(page.main);
	let generation = 0;
	const money = (value) => Number(value).toLocaleString("en-KE", { style: "currency", currency: "KES" });
	async function load() {
		const id = ++generation;
		const args = Object.fromEntries(filters.map((f) => [f.df.fieldname, f.get_value() || ""]));
		if (!args.company || !args.from_date || !args.to_date) return;
		const { message: r } = await frappe.call({ method: "weft_mpesa.reporting.analytics", type: "GET", args });
		if (id !== generation) return;
		root.empty();
		const open = (i, extra = {}) => frappe.set_route("query-report", reports[i], { ...args, ...extra });
		const grid = $('<div class="row">').appendTo(root);
		for (const [index, title, value] of [
			[0, "Verified collections", money(r.total)],
			[
				2,
				"Verified or paid / all prompts",
				r.attempts ? Math.round((100 * r.success) / r.attempts) + "% · " + r.success + "/" + r.attempts : "—",
			],
			[3, "Unallocated payments", r.exceptions],
		]) {
			const card = $('<button class="col-sm-4 btn btn-default text-left p-3">')
				.on("click", () => open(index))
				.appendTo(grid);
			$("<div>").text(__(title)).appendTo(card);
			$("<h4>").text(value).appendTo(card);
		}
		for (const [label, series] of [
			["Daily collections", r.days],
			["By branch", r.branches],
		]) {
			$("<h5 class='mt-4'>").text(__(label)).appendTo(root);
			const max = Math.max(1, ...Object.values(series).map(Number));
			for (const [key, value] of Object.entries(series).sort()) {
				const line = $('<button class="btn btn-link btn-block text-left">')
					.appendTo(root)
					.on("click", () => open(0, series === r.days ? { from_date: key, to_date: key } : { branch: key }));
				line.text(key + " · " + money(value));
				$("<div>")
					.css({ height: 6, width: (100 * Number(value)) / max + "%", background: "var(--primary)" })
					.appendTo(line);
			}
		}
		reports.forEach((label, i) =>
			$('<button class="btn btn-default mr-2 mt-3">')
				.text(__(label))
				.on("click", () => open(i))
				.appendTo(root),
		);
	}
	page.set_primary_action(__("Refresh"), load);
	if (frappe.user.has_role("System Manager"))
		page.add_inner_button(__("Schedules"), () => frappe.set_route("List", "Weft Report Schedule"));
	frappe.pages["weft-analytics"].wrapper = wrapper;
	wrapper.refresh_analytics = load;
};
frappe.pages["weft-analytics"].on_page_show = (w) => w.refresh_analytics();
