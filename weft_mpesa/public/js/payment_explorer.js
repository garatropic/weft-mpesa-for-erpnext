// Same-site developer console. Use the logged-in Frappe session and native CSRF handling.
frappe.ui.form.on("Weft Company Settings", {
	refresh(frm) {
		if (frm.doc.environment !== "Sandbox" || !frappe.user.has_role("System Manager")) return;
		const actions = {
			"accounts.list_available": [
				"GET",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
				},
			],
			"approvals.get": [
				"GET",
				{
					kind: "Weft Checkout Claim",
					name: "TEST-RECEIPT",
				},
			],
			"approvals.submit": [
				"POST",
				{
					kind: "Weft Checkout Claim",
					name: "TEST-RECEIPT",
					action: "Approve",
					revision: "2026-01-01 12:00:00",
					idempotency_key: "synthetic-approvals.submit",
				},
			],
			"approvals.transition": [
				"POST",
				{
					kind: "Weft Checkout Claim",
					name: "TEST-RECEIPT",
					action: "Approve",
					revision: "2026-01-01 12:00:00",
					idempotency_key: "synthetic-approvals.transition",
				},
			],
			"payments.search": [
				"GET",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
					account: "TEST-ACCOUNT",
					code: "TESTCODE12",
					start: 0,
					limit: 20,
				},
			],
			"payments.get_receipt": [
				"GET",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
					account: "TEST-ACCOUNT",
					receipt: "TEST-RECEIPT",
				},
			],
			"payments.reserve": [
				"POST",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
					account: "TEST-ACCOUNT",
					receipt: "TEST-RECEIPT",
					code: "TESTCODE12",
					idempotency_key: "synthetic-payments.reserve",
				},
			],
			"payments.alternative": [
				"POST",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
					account: "TEST-ACCOUNT",
					request_id: "TEST-REQUEST",
					idempotency_key: "synthetic-payments.alternative",
				},
			],
			"payments.match": [
				"POST",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
					account: "TEST-ACCOUNT",
					reservation: "TEST-RECEIPT",
					generation: "TEST-GENERATION",
					idempotency_key: "synthetic-payments.match",
				},
			],
			"payments.renew": [
				"POST",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
					account: "TEST-ACCOUNT",
					reservation: "TEST-RECEIPT",
					generation: "TEST-GENERATION",
					idempotency_key: "synthetic-payments.renew",
				},
			],
			"payments.release": [
				"POST",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
					account: "TEST-ACCOUNT",
					reservation: "TEST-RECEIPT",
					generation: "TEST-GENERATION",
					idempotency_key: "synthetic-payments.release",
				},
			],
			"payments.checkout_state": [
				"GET",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
					account: "TEST-ACCOUNT",
				},
			],
			"stk.request": [
				"POST",
				{
					kind: "POS Invoice",
					sale: "TEST-SALE",
					account: "TEST-ACCOUNT",
					phone: "0700000000",
					amount: 2450,
					idempotency_key: "synthetic-stk.request",
				},
			],
			"stk.status": [
				"GET",
				{
					request_id: "TEST-REQUEST",
				},
			],
			"stk.check_status": [
				"POST",
				{
					request_id: "TEST-REQUEST",
					idempotency_key: "synthetic-stk.check_status",
				},
			],
		};
		frm.add_custom_button(
			__("API explorer"),
			() => {
				const show = () => {
					const method = dialog.get_value("method") || "accounts.list_available";
					const [verb, input] = actions[method];
					dialog.set_value("payload", JSON.stringify(input, null, 2));
					dialog.fields_dict.output.$wrapper
						.empty()
						.text(verb + " /api/method/weft_mpesa.api.v1." + dialog.get_value("method"));
				};
				const dialog = new frappe.ui.Dialog({
					title: __("Weft API · Synthetic sandbox only"),
					fields: [
						{
							fieldname: "method",
							fieldtype: "Select",
							options: Object.keys(actions),
							label: __("Method"),
							default: "accounts.list_available",
							onchange: show,
						},
						{ fieldname: "payload", fieldtype: "Code", options: "JSON", label: __("Arguments") },
						{ fieldname: "output", fieldtype: "HTML" },
					],
					primary_action_label: __("Run request"),
					primary_action(values) {
						const type = actions[values.method][0];
						const run = async () => {
							const response = await frappe.call({
								method: "weft_mpesa.api.v1." + values.method,
								args: JSON.parse(values.payload),
								type,
								freeze: true,
							});
							dialog.fields_dict.output.$wrapper
								.empty()
								.append($("<pre>").text(JSON.stringify(response.message, null, 2)));
						};
						if (type === "POST")
							frappe.confirm(__("This changes sandbox data and can send a payment prompt. Continue?"), run);
						else run();
					},
				});
				dialog.show();
				show();
			},
			__("Developer"),
		);
	},
});
