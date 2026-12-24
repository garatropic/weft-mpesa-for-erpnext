// Sandbox activation checklist panel on Weft M-Pesa Account (simulation, credentials, C2B, KES 1 STK and approvals).
frappe.ui.form.on("Weft M-Pesa Account", {
	refresh(frm) {
		const state = frm.doc.__onload?.activation;
		const panel = frm.fields_dict.activation_panel.$wrapper.empty();
		const note = (text) => $("<p>").text(text).appendTo(panel);
		if (frm.is_new() || !state) {
			note(__("Save the company, collection number, ledger and Mode of Payment to start setup checks."));
			return;
		}
		if (state.message) note(state.message);
		if (!state.version) return;
		const names = {
			simulation: __("Test allocation"),
			credentials: __("Check credentials"),
			c2b: __("Check C2B delivery and timeout"),
			stk: state.pending_stk ? __("Check test prompt") : __("Send KES 1 test prompt"),
		};
		const button = (label, action) =>
			$("<button type='button' class='btn btn-default btn-sm mr-2'>")
				.text(label)
				.on("click", action)
				.appendTo(panel);
		const run = async (method, args) => {
			if (frm.is_dirty()) return frappe.msgprint(__("Save changes and reload before continuing."));
			const { message } = await frappe.call({
				method: "weft_mpesa." + method,
				type: "POST",
				freeze: true,
				args: { name: frm.doc.name, expected: state.version, ...args },
			});
			if (message) frappe.show_alert(message);
			await frm.reload_doc();
		};
		if (state.production) {
            if(state.refund) {
                note(__("Refund wallet, ledger and KES limit") + " · " + state.funding.join(" · "));
                if(state.refund_active)note(__("Refund route approved"));
                else button(state.refund_pending?__("Approve refund route"):__("Confirm refund route"),()=>frappe.confirm(
                    __("Confirm the provider authorization, funding ledger, limit, recipient checks and independent evidence route?"),
                    ()=>run("activation.refund_route",{expected:state.refund,review:state.refund_pending})));
            }
			note(state.active ? __("Production active") : __("Production requires independent review."));
			if (!state.active)
				button(state.pending ? __("Approve production") : __("Confirm production setup"), () =>
					frappe.confirm(
						__(
							"Confirm provider entitlement, sandbox evidence, finance sign-off and recovery checks for this account?",
						),
						() => run("activation.production", { review: state.pending }),
					),
				);
			return;
		}
		const test = (name, values = {}) => run("activation_tests.run", { test: name, ...values });
		note(state.active ? __("Active · Sandbox") : __("Sandbox setup"));
		if (state.paused) note(__("New requests are paused for this company."));
		for (const name of state.checks) {
			const missing = state.missing.includes(name);
			$("<div class='mb-2'>")
				.text((missing ? "○ " : "✓ ") + names[name])
				.appendTo(panel);
		}
		if (state.result && !state.missing.includes("simulation")) {
			for (const result of [].concat(state.result)) note(result);
		}
		if (state.active) return;
		if (state.pending_stk || state.uncertain) {
			button(__("Resolve previous test"), () =>
				frappe.confirm(
					__(
						"Have you independently confirmed with Safaricom that the previous attempt ended? A fresh test will be required.",
					),
					() => run("activation_tests.reconcile", {}),
				),
			);
		}
		for (const name of state.missing) {
			if (name !== "simulation" && !state.paused) {
				note(__("Pause new requests before connected tests."));
				break;
			}
			if (name === "stk" && state.uncertain) continue;
			if (["stk", "c2b"].includes(name) && state.missing.includes("credentials")) continue;
			button(names[name], () => {
				if (name === "c2b")
					return frappe.prompt(
						[
							{ fieldname: "value", fieldtype: "Data", label: __("Sandbox C2B receipt code"), reqd: 1 },
							{
								fieldname: "timeout",
								fieldtype: "Select",
								options: "\nCancelled\nCompleted",
								label: __("Timeout verified with Safaricom"),
								reqd: 1,
							},
						],
						(values) => test(name, values),
						__("Confirm delivery and external validation"),
						__("Check"),
					);
				if (name === "stk" && !state.pending_stk)
					return frappe.prompt(
						[
							{
								fieldname: "value",
								fieldtype: "Data",
								label: __("Authorized sandbox mobile number"),
								reqd: 1,
							},
						],
						(values) => test(name, values),
						__("Sandbox · KES 1"),
						__("Send test prompt"),
					);
				return test(name);
			});
		}
		for (const action of state.actions)
			button(__(action) + " · " + __("Activation"), () => run("activation.approve", { action }));
		if (!state.missing.length && !state.actions.length)
			note(__("Check pending approvals and the company workflow."));
	},
});
