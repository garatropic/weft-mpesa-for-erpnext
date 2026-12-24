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
			"stk.order_history": [
				"GET",
				{
					sale: "TEST-ORDER",
				},
			],
			"finance.propose_match": [
				"POST",
				{
					receipt: "TEST-RECEIPT",
					entry: "TEST-PAYMENT-ENTRY",
					reason: "Match manual entry",
					key: "synthetic-finance-match-01",
				},
			],
			"finance.request_reallocation": [
				"POST",
				{
					receipt: "TEST-RECEIPT",
					targets: { "TEST-INVOICE": "500.00" },
					revision: "2026-01-01 12:00:00",
					reason: "Move payment to open invoice",
					key: "synthetic-finance-realloc-01",
				},
			],
			"finance.request_refund": [
				"POST",
				{
					receipt: "TEST-RECEIPT",
					amount: "120.00",
					destination: "254700000001",
					evidence: "TEST-PRIVATE-FILE",
					reason: "Return excess credit",
					key: "synthetic-finance-refund-01",
				},
			],
			"finance.report_reversal": [
				"POST",
				{
					account: "TEST-ACCOUNT",
					original: "TESTCODE12",
					code: "TESTREV001",
					event_date: "2026-03-11",
					amount: "500.00",
					reason: "External M-Pesa reversal",
					key: "synthetic-finance-reversal-01",
				},
			],
			"finance.status": [
				"GET",
				{
					operation: "refund",
					request_id: "TEST-REQUEST",
				},
			],
			"reconciliation.daily": [
				"GET",
				{
					account: "TEST-ACCOUNT",
					day: "2026-03-11",
				},
			],
			"reconciliation.discrepancies": [
				"GET",
				{
					account: "TEST-ACCOUNT",
					day: "2026-03-11",
					revision: "REPLACE_WITH_DAILY_REVISION",
					cursor: 0,
					limit: 50,
				},
			],
			"reconciliation.candidates": [
				"GET",
				{
					account: "TEST-ACCOUNT",
					day: "2026-03-11",
					revision: "REPLACE_WITH_DAILY_REVISION",
					cursor: 0,
					limit: 50,
				},
			],
			"reconciliation.propose_fees": [
				"POST",
				{
					account: "TEST-ACCOUNT",
					day: "2026-03-11",
					revision: "REPLACE_WITH_DAILY_REVISION",
					key: "synthetic-fees-01",
					codes: ["SAMPLE002"],
				},
			],
			"reconciliation.propose_settlement": [
				"POST",
				{
					account: "TEST-ACCOUNT",
					day: "2026-03-11",
					revision: "REPLACE_WITH_DAILY_REVISION",
					key: "synthetic-settlement-01",
					transfer: "TRANSFER001",
					ledger: "TEST-BANK-LEDGER",
					receipts: ["SAMPLE001"],
					deductions: ["SAMPLE002"],
				},
			],
			"reconciliation.status": [
				"GET",
				{
					account: "TEST-ACCOUNT",
					operation: "fees",
					request_id: "TEST-REQUEST",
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
						let args;
						try {
							args = JSON.parse(values.payload);
						} catch {
							args = null;
						}
						if (!args || typeof args !== "object" || Array.isArray(args))
							return frappe.msgprint(__("Enter a valid JSON object before running the request."));
						const type = actions[values.method][0];
						const run = async () => {
							const response = await frappe.call({
								method: "weft_mpesa.api.v1." + values.method,
								args,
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
