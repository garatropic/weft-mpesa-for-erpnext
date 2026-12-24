// Desk dialogs and approval actions for matching, reallocations, refunds, reversals and finance workflow templates.
(() => {
	if (frappe.weft_finance) return;
	const types = {
		matching: "Weft Posting",
		reallocation: "Weft Reallocation",
		refund: "Weft Refund Request",
		reversal: "Weft Reversal",
	};
	const escape = frappe.utils.escape_html;
	const call = async (method, args) =>
		(
			await frappe.call({
				method: "weft_mpesa.finance.desk." + method,
				args,
				type: "POST",
				freeze: true,
			})
		).message;
	const field = (fieldname, label, fieldtype = "Data", options = "", reqd = 1) => ({
		fieldname,
		label: __(label),
		fieldtype,
		options,
		reqd,
	});
	const reason = () => field("reason", "Reason", "Small Text");
	const evidence = () => ({
		...field("proof", "Private evidence", "Link", "File"),
		get_query: () => ({ filters: { is_private: 1 } }),
	});
	const amount = () => field("amount", "Amount (KES)");
	const phone = () => field("recipient", "Recipient (254…)", "Password");
	const eventFields = () => [
		field("code", "Provider transaction code"),
		field("event_date", "Transaction date", "Date"),
	];

	function submit(operation, ctx) {
		const key = crypto.randomUUID();
		return async (data) => {
			const result = await call("submit", { operation, receipt: ctx.receipt || "", key, data });
			await frappe.set_route("Form", types[operation], result.request_id);
			if (operation === "matching") await ctx.refresh?.();
		};
	}

	function reversal(ctx) {
		frappe.prompt(
			[
				{ ...field("account", "M-Pesa account", "Link", "Weft M-Pesa Account"), default: ctx.account },
				{ ...field("original", "Original receipt code"), default: ctx.original },
				...eventFields(),
				amount(),
				reason(),
			],
			submit("reversal", ctx),
			__("Report external reversal"),
			__("Send for review"),
		);
	}
	frappe.weft_finance = { reversal };

	async function refund(ctx) {
		const send = submit("refund", ctx);
		const dialog = new frappe.ui.Dialog({
			title: __("Request refund"),
			fields: [
				{ fieldname: "balance", fieldtype: "HTML" },
				{
					...field("credit_note", "Credit note, if applicable", "Link", "Sales Invoice", 0),
					get_query: () => ({
						filters: { customer: ctx.customer, company: ctx.company, is_return: 1, docstatus: 1 },
					}),
					onchange: () => refresh(),
				},
				amount(),
				{
					...phone(),
					fieldname: "destination",
					description: __("Confirm the original payer directly in the provider record."),
				},
				...(ctx.alternate
					? [field("alternate", "Request an alternative recipient", "Check", "", 0)]
					: []),
				{ ...evidence(), fieldname: "evidence" },
				reason(),
			],
			primary_action_label: __("Reserve and request approval"),
			async primary_action(values) {
				await send(values);
				dialog.hide();
			},
		});
		async function refresh() {
			const note = dialog.get_value("credit_note") || "";
			const credit = await call("balance", { receipt: ctx.receipt, credit_note: note });
			if ((dialog.get_value("credit_note") || "") !== note) return;
			const box = dialog.fields_dict.balance.$wrapper.empty();
			$("<p>")
				.text(__("Available credit: KES {0}", [credit]))
				.appendTo(box);
			if (Number(credit) > 0) dialog.enable_primary_action();
			else {
				dialog.disable_primary_action();
				$("<p>")
					.text(
						__(
							"Check pending refunds. For returned goods, submit a credit note, then reopen this payment.",
						),
					)
					.appendTo(box);
				for (const row of ctx.allocations) {
					if (frappe.model.can_create("Sales Invoice"))
						$("<button type='button' class='btn btn-default btn-sm'>")
							.text(__("Create credit note for {0}", [row.invoice]))
							.on("click", () => {
								dialog.hide();
								frappe.model.open_mapped_doc({
									method: "erpnext.accounts.doctype.sales_invoice.sales_invoice.make_sales_return",
									source_name: row.invoice,
								});
							})
							.appendTo(box);
					$("<button type='button' class='btn btn-default btn-sm'>")
						.text(__("Open invoice {0} for return", [row.invoice]))
						.on("click", () => {
							dialog.hide();
							frappe.set_route("Form", "Sales Invoice", row.invoice);
						})
						.appendTo(box);
				}
			}
		}
		dialog.show();
		await refresh();
	}

	function reallocate(ctx) {
		const send = submit("reallocation", ctx);
		const dialog = new frappe.ui.Dialog({
			title: __("Reallocate payment"),
			fields: [
				{
					fieldname: "rows",
					fieldtype: "Table",
					label: __("New allocations. Leave money unallocated for customer credit."),
					data: ctx.allocations,
					fields: [
						{
							...field("invoice", "Invoice", "Link", "Sales Invoice"),
							in_list_view: 1,
							get_query: () => ({
								filters: { company: ctx.company, customer: ctx.customer, docstatus: 1, is_return: 0 },
							}),
						},
						{ ...amount(), in_list_view: 1 },
					],
				},
				reason(),
			],
			primary_action_label: __("Preview balances"),
			async primary_action(values) {
				const rows = values.rows || [];
				const targets = Object.fromEntries(rows.map((row) => [row.invoice, String(row.amount)]));
				if (Object.keys(targets).length !== rows.length)
					return frappe.msgprint(__("Use one row per invoice."));
				const text = await call("preview", { receipt: ctx.receipt, targets });
				frappe.confirm(
					escape(text).replaceAll("\n", "<br>") + "<br>" + __("Send for approval?"),
					async () => {
						await send({ targets, revision: ctx.revision, reason: values.reason });
						dialog.hide();
					},
				);
			},
		});
		dialog.show();
	}

	async function payment(frm) {
		const { name, doctype: kind } = frm.doc;
		if (kind === "Payment Entry" && (frm.doc.docstatus !== 1 || frm.doc.payment_type !== "Receive"))
			return;
		const ctx = await call("context", { kind, name });
		if (frm.doc.name !== name || !ctx.receipt) return;
		ctx.refresh = () => frm.reload_doc();
		if (ctx.entries?.length) {
			frm.add_custom_button(__("Match Payment Entry"), () =>
				frappe.prompt(
					[
						{
							...field("entry", "Existing Payment Entry", "Select"),
							options: ctx.entries.map((row) => ({
								value: row.name,
								label: [row.name, row.party, row.received_amount, row.paid_to].join(" · "),
							})),
						},
						reason(),
					],
					submit("matching", ctx),
					__("Match without posting"),
					__("Propose match"),
				),
			);
		}
		if (!ctx.entry) return;
		frm.add_custom_button(__("Request refund"), () => refund(ctx), __("Finance"));
		frm.add_custom_button(__("Reallocate"), () => reallocate(ctx), __("Finance"));
		frm.add_custom_button(__("Report reversal"), () => reversal(ctx), __("Finance"));
		frm.add_custom_button(
			__("Wrong customer"),
			() =>
				frappe.prompt(
					[field("correct_customer", "Correct customer", "Link", "Customer"), reason()],
					(data) => submit("reallocation", ctx)({ ...data, revision: ctx.revision }),
					__("Review customer correction"),
					__("Request approval"),
				),
			__("Finance"),
		);
	}

	async function review(frm, operation) {
		const doc = frm.doc;
		const state = await call("state", { operation, name: doc.name });
		if (frm.doc !== doc) return;
		function button(action, fields = []) {
			const run = async (data) => {
				await call("transition", { operation, name: doc.name, revision: state.revision, action, data });
				await frm.reload_doc();
			};
			frm.add_custom_button(__(action), () =>
				fields.length
					? frappe.prompt(fields, run, __(action), __("Confirm"))
					: frappe.confirm(__("Confirm {0} for this request?", [escape(action)]), () => run({})),
			);
		}
		if (doc.verification === "Conflict")
			frm.set_intro(
				__("Provider details conflict. Retain proof and investigate before any further transfer."),
				"orange",
			);
		if (doc.conflict) {
			frm.set_intro(
				__("Suspended. Review overlapping refunds and the reversal before continuing."),
				"orange",
			);
			if (operation === "reversal" && (!doc.resolution || doc.status === "Declined"))
				button("Resolve conflict", [
					reason(),
					evidence(),
					field("correction", "Submitted correction for completed refunds", "Link", "Journal Entry", 0),
				]);
		}
		if (
			operation === "reversal" &&
			doc.receipt &&
			doc.verification === "Reported" &&
			doc.reported_by !== frappe.session.user
		)
			button("Dismiss report", [evidence(), reason()]);
		if (operation === "reversal" && !doc.receipt) button("Locate receipt");
		if (
			(!doc.conflict || doc.resolution) &&
			(operation !== "reversal" || doc.verification === "Verified")
		)
			for (const action of state.actions) button(action);
		if (doc.status === "Awaiting correction") {
			frm.set_intro(
				__(
					"Check both customer balances. Complete the approved correction in ERPNext, then link its submitted Journal Entry.",
				),
				"blue",
			);
			frm.add_custom_button(__("Open Journal Entries"), () =>
				frappe.set_route("List", "Journal Entry", { company: doc.company }),
			);
			button("Link correction", [
				field("journal", "Submitted Journal Entry", "Link", "Journal Entry"),
				reason(),
			]);
		}
		if (operation === "refund") {
			if (!doc.conflict && doc.status === "Approved" && !doc.operator) {
				if (doc.recipient_confirmed_by) {
					if (doc.funding_code) button("Send Refund", [phone()]);
					else button("Start execution", [phone()]);
				} else if (doc.proposed_by !== frappe.session.user)
					button("Confirm recipient", [
						{
							...phone(),
							fieldname: "number",
							description: __(
								"Check the original payer or approved exception. For automatic refunds, confirming sends the money immediately.",
							),
						},
						evidence(),
					]);
				else
					frm.set_intro(
						__("A second person must confirm the recipient before portal execution."),
						"blue",
					);
			}
			if (!doc.conflict && ["Awaiting approval", "Approved"].includes(doc.status))
				button("Cancel request");
			if (doc.status === "Executing" && doc.operator === frappe.session.user)
				button("Report transfer", eventFields());
		}
		if (
			operation === "refund" &&
			["Executing", "Awaiting verification"].includes(doc.status) &&
			doc.operator !== frappe.session.user &&
			doc.verification !== "Conflict"
		)
			button("Confirm failed transfer", [
				evidence(),
				reason(),
				field("confirmation", "Enter FAILED after checking final failure in the portal"),
			]);
		if (
			doc.verification === "Reported" &&
			doc.reported_by !== frappe.session.user &&
			doc.status !== "Needs review"
		)
			button("Verify", [
				{
					fieldtype: "HTML",
					options: __(
						"Independently check a completed transaction in the M-Pesa Business portal. Enter what you see there.",
					),
				},
				field("kind", "Event type", "Select", "\nWeft Refund Request\nWeft Reversal"),
				field("shortcode", "Shortcode"),
				field("original", "Original receipt code"),
				...eventFields(),
				amount(),
				...(operation === "refund"
					? [
							phone(),
							...(!doc.alternate
								? [{ ...phone(), fieldname: "payer", label: __("Original payer") }]
								: []),
						]
					: []),
				evidence(),
			]);
		if (!doc.conflict && doc.status === "Accounting retry") button("Retry accounting");
	}

	function workflowButtons(frm) {
		const workflows = {
			...types,
			daily: "Weft Daily Review",
			settlement: "Weft Settlement",
			fees: "Weft Fee Proposal",
			opening: "Weft Opening Balance",
		};
		const select = [field("operation", "Operation", "Select", Object.keys(workflows).join("\n"))];
		const settings = frm.doc.name;
		for (const [op, document_type] of Object.entries(workflows)) {
			frm.set_query(op + "_template", () => ({ filters: { document_type, is_active: 0 } }));
		}
		frm.add_custom_button(__("Preview finance workflow"), () =>
			frappe.prompt(
				select,
				async ({ operation }) => {
					const result = await call("preview_policy", {
						settings,
						operation,
						mode: frm.doc[operation + "_approval"] || "",
						template_name: frm.doc[operation + "_template"] || "",
						default: frm.doc.approval_policy,
					});
					const steps = result.steps.map((s) =>
						[s.state, s.action, s.allowed, s.next_state].map(escape).join(" → "),
					);
					frappe.msgprint({ title: escape(result.mode), message: steps.join("<br>") });
				},
				__("Preview finance workflow"),
				__("Preview"),
			),
		);
		if (frappe.model.can_create("Workflow"))
			frm.add_custom_button(__("Create finance template"), () =>
				frappe.prompt(
					select,
					async ({ operation }) => {
						const mode = frm.doc[operation + "_approval"] || frm.doc.approval_policy;
						const name = await call("template", { settings, operation, mode });
						await frm.set_value(operation + "_template", name);
						frappe.msgprint(
							__(
								"Template selected. Preview the workflow, then save and confirm your changes. Open the linked Workflow to edit roles and stages. Keep it inactive.",
							),
						);
					},
					__("Create finance template"),
					__("Create"),
				),
			);
	}

	const handlers = {
		async refresh(frm) {
			if (frm.is_new() || !frappe.user.has_role("Accounts Manager")) return;
			const op = Object.keys(types).find((k) => types[k] === frm.doctype);
			if (frm.doctype === "Weft Company Settings") {
				workflowButtons(frm);
				return;
			}
			if (op && (op !== "matching" || frm.doc.status === "Match review")) return review(frm, op);
			await payment(frm);
		},
	};
	for (const kind of [
		...Object.values(types),
		"Weft Company Settings",
		"Payment Entry",
		"Weft Verified Receipt",
	])
		frappe.ui.form.on(kind, handlers);
})();
