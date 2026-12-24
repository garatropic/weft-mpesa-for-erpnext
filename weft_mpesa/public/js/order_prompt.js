// Desk Sales Order deposit STK Push dialog, idempotent retry guard and latest-20 prompt history.
(() => {
	const call = async (method, args, type = "GET") => (await frappe.call({
		method: "weft_mpesa.api.v1." + method, args, type, freeze: type === "POST",
	})).message;
	const key = () => crypto.randomUUID();
	// Keep ambiguous attempts only in this Desk form, never in browser storage.
	const attempts = new WeakMap();
	const closed = ["Verified", "Paid", "Cancelled", "Failed", "Rejected"];
	const money = (amount) => format_currency(Number(amount), "KES");

	function prompt(frm, accounts) {
		const sale = frm.doc.name;
		const selected = () => accounts.find(a => a.account === dialog.get_value("account"));
		const preferred = accounts.find(a => a.preferred) || (accounts.length === 1 && accounts[0]);
		function update() {
			const row = selected();
			if (!row) {
				dialog.fields_dict.balance.$wrapper.empty();
				dialog.set_value("amount",null);
				return;
			}
			const info = dialog.fields_dict.balance.$wrapper.empty();
			$("<strong>").text(__("Available advance {0}", [money(row.maximum)])).appendTo(info);
			const more = $("<details>").appendTo(info);
			$("<summary>").text(__("View breakdown")).appendTo(more);
			for (const [label, value] of [[__("Unbilled"),row.unbilled],[__("Posted advances"),row.posted],[__("Verified, awaiting posting"),row.reserved]]) {
				$("<div>").text(label + " · " + money(value)).appendTo(more);
			}
			dialog.set_df_property("amount","read_only",!row.partial);
			dialog.set_df_property("maximum","hidden",!row.partial);
			dialog.set_value("amount",row.partial ? null : row.maximum);
		}
		const dialog = new frappe.ui.Dialog({
			title: __("Request M-Pesa payment · {0}", [accounts[0].environment]),
			fields: [
				{fieldname:"account",fieldtype:"Select",label:__("M-Pesa account"),reqd:1,
					options:[{value:"",label:__("Choose an account")},...accounts.map(a => ({value:a.account,label:a.account_type+" · "+a.shortcode}))],
					onchange:update},
				{fieldname:"balance",fieldtype:"HTML"},
				{fieldname:"amount",fieldtype:"Int",label:__("Amount (KES)"),reqd:1},
				{fieldname:"maximum",fieldtype:"Button",label:__("Use maximum amount"),click:() => dialog.set_value("amount",selected()?.maximum)},
				{fieldname:"phone",fieldtype:"Data",label:__("Payer mobile number"),reqd:1,description:__("Use an authorized number. Never enter a PIN.")},
			],
			primary_action_label: __("Send prompt"),
			async primary_action(values) {
				if (!selected() || values.amount <= 0 || values.amount > selected().maximum)
					return frappe.msgprint(__("Enter a positive amount within the available advance."));
				const intent = JSON.stringify([sale, values.account, values.amount, values.phone]);
				const previous = attempts.get(frm);
				const requestKey = previous?.intent === intent ? previous.key : key();
				attempts.set(frm, { intent, key: requestKey });
				dialog.disable_primary_action();
				try {
					const result = await call("stk.request", {
						kind: "Sales Order", sale, account: values.account, amount: values.amount,
						phone: values.phone, idempotency_key: requestKey,
					}, "POST");
					if (!result?.request_id) throw new Error();
					attempts.delete(frm);
					frappe.show_alert(__("Request saved. Check payment status on this order."));
				} catch (error) {
					// Frappe displays validation messages. Keep entered values available for correction.
					if ((error?.responseJSON || error)?.exc_type === "ValidationError") {
						dialog.enable_primary_action();
						return;
					}
					frappe.msgprint(__("The request may have reached Safaricom. Check STK history before sending another prompt."));
					dialog.hide();
					if (frm.doc.name === sale) await frm.reload_doc();
					return;
				}
				dialog.hide();
				if (frm.doc.name === sale) await frm.reload_doc();
			},
		});
		dialog.show();
		if (preferred) dialog.set_value("account",preferred.account);
	}

	function history(rows) {
		const dialog = new frappe.ui.Dialog({title:__("STK history · Latest 20"),fields:[{fieldtype:"HTML",fieldname:"rows"}]});
		for (const row of rows) {
			const line = $("<div class='mb-3'>").appendTo(dialog.fields_dict.rows.$wrapper);
			$("<div>").text([frappe.datetime.str_to_user(row.created),money(row.amount),__(row.posting_status || row.status)].join(" · ")).appendTo(line);
			if (row.posting) $("<button class='btn btn-xs btn-default mr-2'>").text(__("View posting")).on("click",() => {
				dialog.hide();
				frappe.set_route("Form","Weft Posting",row.posting);
			}).appendTo(line);
			if (row.payment_entry) $("<button class='btn btn-xs btn-default'>").text(row.payment_entry).on("click",() => {
				dialog.hide();
				frappe.set_route("Form","Payment Entry",row.payment_entry);
			}).appendTo(line);
		}
		dialog.show();
	}

	frappe.ui.form.on("Sales Order",{
		async refresh(frm) {
			if (!frm.doc.docstatus || frm.doc.currency !== "KES") return;
			const sale = frm.doc.name;
			const rows = await call("stk.order_history",{sale});
			if (frm.doc.name !== sale) return;
			const latest = rows[0];
			if (latest && !closed.includes(latest.status)) attempts.delete(frm);
			if (latest) {
				frm.add_custom_button(__("STK history"),() => history(rows));
				frm.dashboard.add_indicator(__("M-Pesa · {0}",[__(latest.posting_status || latest.status)]),latest.status==="Paid" ? "green":"blue");
				if (latest.payment_entry) frm.add_custom_button(__("Payment Entry"),() => frappe.set_route("Form","Payment Entry",latest.payment_entry));
				if (latest.can_check) frm.add_custom_button(__("Check payment status"),async () => {
					await call("stk.check_status",{request_id:latest.request_id,idempotency_key:key()},"POST");
					await frm.reload_doc();
				});
				if (!closed.includes(latest.status)) return;
			}
			if (frm.doc.docstatus !== 1) return;
			const accounts = (await call("accounts.list_available",{kind:"Sales Order",sale})).filter(a => a.can_prompt);
			if (accounts.length && frm.doc.name === sale) frm.add_custom_button(__("STK Push"),() => prompt(frm,accounts));
		},
	});
})();
