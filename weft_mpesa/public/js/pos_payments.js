// Use the native checkout and its saved invoice. Never submit or post from this dialog.
(() => {
	const page = frappe.pages["point-of-sale"];
	const original = page.refresh;
	const held = new Map();
	const api = async (method, args, write = false) => {
		const { message } = await frappe.call({
			method: "weft_mpesa.api.v1." + method,
			type: write ? "POST" : "GET",
			args: write ? { ...args, idempotency_key: crypto.randomUUID() } : args,
		});
		return message;
	};
	const owner = (args, r) => ({ ...args, reservation: r.reservation, generation: r.generation });
	const active = (sale) =>
		frappe.get_route()[0] === "point-of-sale" &&
		window.cur_pos?.frm?.doc?.name === sale &&
		!cur_pos.frm.doc.docstatus &&
		document.visibilityState === "visible";
	function track(args, row, minutes) {
		const key = row.reservation;
		if (held.get(key)?.generation === row.generation) return;
		clearInterval(held.get(key)?.timer);
		const timer = setInterval(
			async () => {
				if (active(args.sale) && navigator.onLine) {
					try {
						await api("payments.renew", owner(args, row), true);
						return;
					} catch {
						frappe.show_alert({ message: __("Recheck your M-Pesa reservation."), indicator: "orange" });
					}
				}
				clearInterval(timer);
				held.delete(key);
			},
			Math.max(15000, (minutes || 5) * 30000),
		);
		held.set(key, { timer, generation: row.generation });
	}
	async function apply(frm, mode, amount) {
		const payment = frm.doc.payments.find((p) => p.mode_of_payment === mode);
		if (!payment) return;
		if (flt(payment.amount) === flt(amount)) return;
		await frappe.model.set_value(payment.doctype, payment.name, "amount", flt(amount));
		frm.refresh_field("payments");
	}
	function button(parent, label, action) {
		return $("<button type='button' class='btn btn-default btn-sm ml-2'>")
			.text(label)
			.appendTo(parent)
			.on("click", async function () {
				this.disabled = true;
				try {
					await action();
				} finally {
					this.disabled = false;
				}
			});
	}
	async function open(frm) {
		const doc = frm.doc;
		if (frm.is_new() || doc.docstatus) return frappe.msgprint(__("Save the checkout draft first."));
		const sale = { kind: doc.doctype, sale: doc.name };
		const accounts = await api("accounts.list_available", sale);
		if (!accounts.length) return frappe.msgprint(__("No M-Pesa account is enabled for this checkout."));
		let version = 0;
		let selected;
		const dialog = new frappe.ui.Dialog({
			title: __("M-Pesa payments"),
			fields: [
				{
					fieldname: "account",
					fieldtype: "Select",
					label: __("Collection account"),
					options: accounts.map((a) => ({ label: a.environment + " · " + a.shortcode, value: a.account })),
					default: accounts[0].account,
					onchange: () => refresh(),
				},
				{ fieldname: "code", fieldtype: "Data", label: __("Customer receipt code") },
				{ fieldname: "list", fieldtype: "HTML" },
			],
			primary_action_label: __("Refresh payments"),
			primary_action: () => refresh(),
		});
		async function refresh() {
			const id = ++version;
			if (!active(doc.name)) return dialog.hide();
			const account = accounts.find((a) => a.account === dialog.get_value("account")) || accounts[0];
			const args = { ...sale, account: account.account };
			const root = dialog.fields_dict.list.$wrapper;
			if (selected !== account.account) {
				selected = account.account;
				root.empty();
				dialog.set_value("code", "");
			}
			if (!navigator.onLine) return root.text(__("Offline. Reconnect to verify payments."));
			let state, results;
			try {
				[state, results] = await Promise.all([
					api("payments.checkout_state", args),
					account.can_claim ? api("payments.search", args) : [],
				]);
			} catch {
				if (version === id) root.text(__("Could not verify payments. Refresh before continuing."));
				return;
			}
			if (version !== id || !active(doc.name)) return;
			root.empty();
			const line = (text) => $("<div class='my-3'>").text(text).appendTo(root);
			async function match(r) {
				await api("payments.match", owner(args, r), true);
				await refresh();
			}
			const use = async (receipt, code) => {
				if (selected !== account.account || !active(doc.name)) return;
				const r = await api("payments.reserve", { ...args, receipt, code }, true);
				await dialog.set_value("code", "");
				await match(r);
			};
			const req = state.request;
			if (req) {
				const row = line(__("STK Push") + " · " + __(req.status));
				if (
					account.can_prompt &&
					["Pending", "Needs reconciliation", "Reported cancellation", "Reported failure"].includes(
						req.status,
					)
				) {
					button(row, __("Check status"), async () => {
						await api("stk.check_status", { request_id: req.name }, true);
						await refresh();
					});
				}
				if (account.can_claim && ["Needs reconciliation", "Unconfirmed"].includes(req.status)) {
					button(row, __("Alternative payment"), () =>
						frappe.confirm(
							__("The original payment may still arrive. Request another payment method?"),
							async () => {
								await match(await api("payments.alternative", { ...args, request_id: req.name }, true));
							},
						),
					);
				}
			}
			if (
				account.can_prompt &&
				(!req ||
					["Paid", "Rejected", "Failed", "Cancelled"].includes(req.status) ||
					(req.status === "Verified" &&
						state.reservations.some(
							(r) => r.reservation === req.receipt_key && ["Matched", "Approved"].includes(r.status),
						)))
			) {
				button(root, __("Send STK Push"), () =>
					frappe.prompt(
						[
							{ fieldtype: "Data", fieldname: "phone", label: __("Payer phone"), reqd: 1 },
							{ fieldtype: "Int", fieldname: "amount", label: __("Amount (KES)"), reqd: 1 },
						],
						async (values) => {
							await api("stk.request", { ...args, ...values }, true);
							await refresh();
						},
						__("Confirm payment to {0}", [account.shortcode]),
						__("Send prompt"),
					),
				);
			}
			for (const r of state.reservations) {
				track(args, r, account.minutes);
				const row = line(
					__(r.status) +
						" · KES " +
						r.applied +
						(flt(r.excess) ? __(" · Held for finance {0}", [r.excess]) : ""),
				);
				if (r.status === "Reserved") button(row, __("Match"), () => match(r));
				button(row, __("Release"), async () => {
					await api("payments.release", owner(args, r), true);
					clearInterval(held.get(r.reservation)?.timer);
					held.delete(r.reservation);
					await refresh();
				});
			}
			if (account.can_claim) {
				if (!results.length && !state.reservations.length) line(__("No available payments. Refresh or find a receipt by its full code."));
				line(
					account.confirmation === "Last four"
						? __("Enter the last four characters. Use the full code if asked.")
						: __("Enter the full receipt code before selecting a payment."),
				);
				button(root, __("Find by full code"), async () => {
					const code = dialog.get_value("code");
					if (!code) return frappe.msgprint(__("Enter the full receipt code."));
					const hits = await api("payments.search", { ...args, code });
					if (selected !== account.account || !active(doc.name)) return;
					if (hits.length !== 1) return frappe.msgprint(__("No unique eligible payment found."));
					frappe.confirm(__("Use KES {0}?", [hits[0].amount]), () => use(hits[0].receipt, code));
				});
				for (const hit of results) {
					const row = line(
						__("Verified") + " · KES " + hit.amount + " · " + frappe.datetime.str_to_user(hit.time),
					);
					button(row, __("Use payment"), () => use(hit.receipt, dialog.get_value("code") || ""));
				}
				await apply(frm, account.mode, state.mode_applied);
			}
		}
		let refreshTimer;
		const reload = () => {
			clearTimeout(refreshTimer);
			refreshTimer = setTimeout(refresh, 250);
		};
		const poll = setInterval(reload, 15000);
		for (const event of ["online", "offline"]) window.addEventListener(event, reload);
		for (const event of ["weft.payment.changed", "weft.stk.status_changed"])
			frappe.realtime.on(event, reload);
		dialog.onhide = () => {
			++version;
			clearInterval(poll);
			clearTimeout(refreshTimer);
			for (const event of ["online", "offline"]) window.removeEventListener(event, reload);
			for (const event of ["weft.payment.changed", "weft.stk.status_changed"])
				frappe.realtime.off(event, reload);
		};
		dialog.show();
		await refresh();
	}
	page.refresh = function (wrapper) {
		original?.call(this, wrapper);
		if (wrapper.weftPayments) return;
		wrapper.weftPayments = new MutationObserver(() => {
			const section = $(wrapper).find(".payment-container .payment-section").first();
			if (section.length && !section.find(".weft-pay").length)
				button(section, __("M-Pesa"), () => open(wrapper.pos.frm)).addClass("weft-pay");
		});
		wrapper.weftPayments.observe(wrapper, { childList: true, subtree: true });
	};
})();
