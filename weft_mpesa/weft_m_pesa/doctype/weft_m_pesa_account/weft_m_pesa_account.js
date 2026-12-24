frappe.ui.form.on("Weft M-Pesa Account", {
	refresh(frm) {
		accountLabels(frm);
		render_daraja_setup(frm);
		if (frm.is_new()) return;
		frm.add_custom_button(__("Transactions"), () =>
			frappe.set_route("List", "Weft M-Pesa Transaction", {paybill: frm.doc.name}));
		frm.add_custom_button(__("Verify transaction"), () => openStatusQuery(frm));
		const verification = frappe.weft_verification;
		delete frappe.weft_verification;
		if (verification?.account === frm.doc.name) openStatusQuery(frm, verification);
		frm.add_custom_button(__("Transaction checks"), () =>
			frappe.set_route("List", "Weft Transaction Check", {paybill: frm.doc.name}));
	},
	account_type(frm) {
		if (frm.is_new() && frm.doc.account_type !== "Till" && frm.doc.stk_shortcode) frm.set_value("stk_shortcode", "");
		accountLabels(frm);
		render_daraja_setup(frm);
	},
	environment: render_daraja_setup,
	callback_base_url: render_daraja_setup,
	consumer_key: render_credential_check,
	consumer_secret: render_credential_check,
	setup(frm) {
		frm.set_query("settlement_bank", () => ({filters: {company: frm.doc.company, is_group: 0, disabled: 0, account_currency: "KES", account_type: "Bank"}}));
		frm.set_query("fee_account", () => ({filters: {company: frm.doc.company, is_group: 0, disabled: 0, account_currency: "KES", root_type: "Expense"}}));
		frm.set_query("fee_center", () => ({filters: {company: frm.doc.company, is_group: 0, disabled: 0}}));
		frm.set_query("collection_account", () => ({filters: {
			company: frm.doc.company, is_group: 0, disabled: 0, account_currency: "KES",
			root_type: "Asset", account_type: ["in", ["Bank", "Cash"]],
		}}));
		frm.set_query("suspense_account", () => ({filters: {
			company: frm.doc.company, is_group: 0, disabled: 0, account_currency: "KES", root_type: "Liability",
		}}));
		frm.set_query("mode_of_payment", () => ({filters: {enabled: 1}}));
		frm.$wrapper.on("dirty.weft_account", () => {
			if (frm.fields_dict?.callback_urls && frm.doc) render_daraja_setup(frm);
		});
	},
});

function accountLabels(frm) {
	const till = frm.doc.account_type === "Till";
	frm.toggle_display("customer_accounts", !till);
	frm.set_df_property("validation_mode", "description", till
		? __("Direct Buy Goods payments go to finance. Validation checks the amount and channel without requiring an invoice reference.")
		: __("Permissive capture requires review of unmatched funds."));
	frm.set_df_property("shortcode", "label", till ? __("Till number") : __("Paybill number"));
	frm.set_df_property("shortcode", "description", till
		? __("Enter the Buy Goods Till number. Direct payments can arrive without an invoice reference and go to finance for matching.")
		: __("Enter the Paybill number. Customers use their invoice reference as the account number."));
}

function render_daraja_setup(frm) {
	render_credential_check(frm);
	const wrapper = frm.fields_dict.callback_urls?.$wrapper;
	if (!wrapper) return;
	wrapper.empty();
	const enabled = frm.doc.__onload?.provisioned;
	const urls = enabled && !frm.is_new() ? frm.doc.__onload?.callback_urls || {} : {};
	if (!frm.is_new() && !enabled) {
		$("<p class='text-warning'>").text(__("This account is not provisioned for this site. Keep requests paused and ask the site administrator to check the environment and account grant.")).appendTo(wrapper);
	} else if (frm.doc.__onload?.offline) {
		$("<p>").text(__("This site is isolated. Callback delivery and registration are disabled.")).appendTo(wrapper);
	} else if (frm.is_new()) {
		$("<p>").text(__("Save the M-Pesa account to generate callback URLs from this site’s public HTTPS address.")).appendTo(wrapper);
	} else if (!Object.keys(urls).length) {
		$("<p>").text(__("A public HTTPS address is missing. Check the site address or open Advanced callback settings for a trusted gateway.")).appendTo(wrapper);
	}

	if (frm.is_dirty() && Object.keys(urls).length) {
		$("<p class='text-warning'>").text(__("Saved callback URLs shown. Save your edits before registering.")).appendTo(wrapper);
	}
	const setup = $("<details class='mt-3'>");
	$("<summary class='font-weight-bold'>").text(__("Set up an M-Pesa account and switch environments")).appendTo(setup);
	const list = $("<ol class='mt-2'>").appendTo(setup);
	for (const step of [
		__("As Accounts Manager, save Weft Company Settings for the KES company and selected environment. Keep requests paused during setup."),
		__("Select the same company and environment here. Enter the Safaricom shortcode for this environment. Choose an active KES bank or cash account and a Mode of Payment mapped to it for this company."),
		frm.doc.account_type === "Till"
			? __("Use the customer-facing Till number for Buy Goods. Confirm the C2B number and STK business shortcode with Safaricom. Direct Till payments go to finance for matching.")
			: __("Use the Paybill number and matching STK passkey. Customers enter the invoice reference as the account number."),
		__("Enter the Daraja app consumer key and secret. Save the M-Pesa account and choose Validate credentials."),
		__("On a public synthetic site, review the generated URLs. Only set the optional base URL when using a trusted gateway."),
		__("Keep requests paused. Choose Register URLs with Safaricom and confirm both destinations. Strict validation requires Cancelled. Tick external validation only after Safaricom confirms activation, then save and review the change."),
		__("Select the default M-Pesa account in Weft Company Settings. Test on a synthetic Sales Invoice. Check the request status before retrying. A callback alone does not verify payment."),
		__("Production requires a supported release and Safaricom approval. Create separate Production company settings and a new M-Pesa account with live credentials and routes. Never convert a Sandbox record. Keep collection paused until verification and finance sign-off."),
	]) {
		$("<li>").text(step).appendTo(list);
	}

	for (const [key, label, description] of [
		["validation", __("C2B validation URL"), __("Checks a payment before completion when Safaricom enables external validation.")],
		["confirmation", __("C2B confirmation URL"), __("Receives payments customers initiate directly from their phones.")],
		["stk", __("STK callback URL"), __("Goes in each STK Push request. Exclude it from C2B registration.")],
	]) {
		if (!urls[key]) continue;
		const row = $("<div class='mb-3'>").appendTo(wrapper);
		$("<div class='control-label'>").text(label).appendTo(row);
		add_callback_copy(row, label, urls[key]);
		$("<small class='text-muted'>").text(description).appendTo(row);
	}
	render_registration(frm, wrapper, urls);
	setup.appendTo(wrapper);
}

function render_registration(frm, wrapper, urls) {
	const state = frm.doc.__onload?.registration;
	if (!state || frm.is_new() || !frm.doc.__onload?.provisioned) return;
	const status = $("<div class='mb-3' role='status'>").appendTo(wrapper);
	const messages = {
		Accepted: __("Registration confirmed. Verify delivery and external validation separately."),
		Rejected: __("Safaricom rejected registration. Check the shortcode, URLs and product access."),
		Unknown: __("Registration outcome unknown. Check URL Management in Daraja or contact Safaricom before retrying."),
		"Retry cleared": __("You confirmed the previous attempt did not register. You can now retry."),
	};
	const reasons = {
		disabled: __("Enable C2B and save before registering."),
		review: __("Resolve pending company and M-Pesa account changes before registering."),
		pause: __("Pause new requests in company settings before registering."),
		credentials: __("Save the consumer key and secret before registering."),
	};
	if (messages[state.status]) {
		$("<p class='font-weight-bold'>").text(messages[state.status]).appendTo(status);
	}
	if (state.attempted) {
		$("<p class='text-muted'>").text(__("Last attempt {0} · {1}", [
			frappe.datetime.str_to_user(state.attempted), state.code,
		])).appendTo(status);
	}
	if (state.status === "Accepted") return;
	if (state.status === "Unknown") {
		$("<a href='https://developer.safaricom.co.ke/' target='_blank' rel='noopener noreferrer'>")
			.text(__("Open Daraja")).appendTo(status);
	}
	if (frm.is_dirty()) return;
	if (state.reason) {
		if (reasons[state.reason]) $("<p>").text(reasons[state.reason]).appendTo(status);
		if (["pause", "review", "disabled"].includes(state.reason)) {
			$("<button type='button' class='btn btn-default btn-sm'>").text(__("Open company settings"))
				.on("click", () => frappe.set_route("Form", "Weft Company Settings", state.settings)).appendTo(status);
		}
		return;
	}
	if (state.status === "Pending") $("<p>").text(__("Check both public routes before registering.")).appendTo(status);
	const uncertain = state.status === "Unknown";
	const button = $("<button type='button' class='btn btn-primary btn-sm'>")
		.text(uncertain ? __("Record Safaricom check") : __("Register URLs with Safaricom")).appendTo(status);
	button.on("click", () => registrationDialog(frm, button, state, urls, uncertain));
}

function registrationDialog(frm, button, state, urls, uncertain) {
	if (frm.is_dirty()) return;
	const fields = [{fieldtype: "HTML", fieldname: "summary"}];
	const matched = __("Safaricom confirmed these exact URLs and timeout");
	const absent = __("Safaricom confirmed no registration");
	if (uncertain) fields.push({
		fieldname: "outcome", fieldtype: "Select", label: __("What did Safaricom confirm?"),
		reqd: 1, options: state.same_target ? ["", matched, absent] : ["", absent],
	});
	const dialog = new frappe.ui.Dialog({
		title: uncertain ? __("Record independent check") : __("Register C2B URLs"),
		fields,
		primary_action_label: uncertain ? __("Record result") : __("Register URLs"),
		secondary_action_label: __("Cancel"),
		secondary_action: () => dialog.hide(),
		async primary_action(values) {
			if (frm.is_dirty()) return dialog.hide();
			const args = { name: frm.doc.name, revision: state.revision };
			if (uncertain) args.outcome = values.outcome === matched ? "matched" : "absent";
			dialog.hide();
			button.prop("disabled", true);
			try {
				await frappe.call({
					method: "weft_mpesa.paybill_setup." + (uncertain ? "reconcile_registration" : "register_urls"),
					type: "POST", args, freeze: true,
					freeze_message: uncertain ? __("Saving result…") : __("Registering callback URLs…"),
				});
				await frm.reload_doc();
			} catch {
				frappe.msgprint(__("Reload the M-Pesa account and check registration status before retrying."));
			}
		},
	});
	const content = dialog.fields_dict.summary.$wrapper;
	$("<h5>").text(__("{0} · {1} {2}", [frm.doc.environment, frm.doc.account_type, frm.doc.shortcode])).appendTo(content);
	for (const [label, url] of [[__("Validation"), urls.validation], [__("Confirmation"), urls.confirmation]]) {
		$("<strong>").css("overflow-wrap", "anywhere").text(label + " · " + new URL(url).host).appendTo(content);
		$("<p>").css("overflow-wrap", "anywhere").text(url).appendTo(content);
	}
	$("<p>").text(state.timeout === "Cancelled"
		? __("Cancelled — Safaricom cancels payment if validation times out.")
		: __("Completed — Safaricom can complete payment if validation times out.")).appendTo(content);
	$("<p>").text(uncertain
		? __("Record only a verified result. This action sends no registration request.")
		: __("This may replace existing C2B destinations. Confirm that you control both addresses.")).appendTo(content);
	dialog.show();
}

function add_callback_copy(row, label, url) {
	const group = $("<div class='d-flex align-items-center'>").appendTo(row);
	const input = $("<input type='text' readonly class='form-control'>")
		.css("min-width", 0).attr("aria-label", label).val(url).appendTo(group);
	$("<button type='button' class='btn btn-default btn-sm ml-2'>")
		.text(__("Copy")).attr("aria-label", __("Copy {0}", [label])).appendTo(group)
		.on("click", async () => {
			try {
				await navigator.clipboard.writeText(url);
				frappe.show_alert({message: __("Copied {0}", [label]), indicator: "green"});
			} catch {
				input[0].select();
				frappe.show_alert(__("Copy the selected URL using your keyboard."));
			}
		});
}

function render_credential_check(frm) {
	const wrapper = frm.fields_dict.credential_check?.$wrapper;
	if (!wrapper) return;
	wrapper.empty();
	const button = $("<button type='button' class='btn btn-default btn-sm'>")
		.text(__("Validate credentials")).appendTo(wrapper);
	const result = $("<p class='mt-2 text-muted' role='status'>").appendTo(wrapper);
	const disabled = !frm.doc.__onload?.provisioned || frm.doc.__onload?.offline;
	const needsSave = frm.is_new() || !frm.doc.consumer_key || !frm.doc.consumer_secret;
	const saveFirst = !disabled && !needsSave && frm.is_dirty();
	if (saveFirst) button.text(__("Save and validate"));
	button.prop("disabled", Boolean(disabled || needsSave));
	if (disabled) {
		result.text(__("Credential checks require a connected, provisioned account."));
	} else if (saveFirst) {
		result.text(__("Saves this form, then checks the saved key and secret with Safaricom."));
	} else if (needsSave) {
		result.text(__("Save your consumer key and secret before testing."));
	} else {
		result.text(__("Checks provider sign-in only. No URLs are registered or payments initiated."));
	}
	const saved = frm.weft_check;
	if (frm.is_dirty()) frm.weft_check = null;
	else if (saved && saved.name === frm.doc.name && saved.revision === frm.doc.revision) {
		result.removeClass("text-muted").addClass(saved.style).text(saved.message);
		button.prop("disabled", saved.busy || Boolean(disabled || needsSave));
	}
	button.on("click", async () => {
		const name = frm.doc.name;
		if (saveFirst) await frm.save();
		if (frm.doc.name !== name || frm.is_dirty() || frm.is_new()) return;
		await checkSavedCredentials(frm);
	});
}

async function checkSavedCredentials(frm) {
	const args = { name: frm.doc.name, revision: frm.doc.revision };
	const state = {...args, busy: true, style: "text-muted", message: __("Checking credentials with Safaricom…")};
	frm.weft_check = state;
	render_credential_check(frm);
	try {
		const response = await frappe.call({
			method: "weft_mpesa.paybill_setup.validate_credentials", type: "POST", args,
		});
		if (response.message === "authenticated") {
			state.style = "text-success";
			state.message = __("Provider sign-in succeeded. The shortcode, STK passkey and callbacks still need separate checks.");
		} else {
			state.style = "text-danger";
			state.message = response.message === "unauthorized"
				? __("Safaricom rejected sign-in. Check the Daraja app’s consumer key and secret.")
				: __("Could not verify provider sign-in. Check connectivity and try again.");
		}
	} catch {
		state.style = "text-danger";
		state.message = __("Credential check failed. Reload the M-Pesa account and try again.");
	} finally {
		state.busy = false;
		if (frm.weft_check === state) render_credential_check(frm);
	}
}

function openStatusQuery(frm, verification = {}) {
	if (frm.is_dirty()) return frappe.msgprint(__("Save your M-Pesa account changes before checking a receipt."));
	const reason = frm.doc.__onload?.status_unavailable;
	if (reason) {
		frappe.msgprint({title: __("Transaction verification"), message: reason});
		return;
	}
	const dialog = new frappe.ui.Dialog({
		title: __("Verify transaction"),
		fields: [
			{fieldtype: "Data", fieldname: "transaction", default: verification.code, label: __("M-Pesa receipt number"), reqd: 1},
			{fieldtype: "Data", fieldname: "amount", default: verification.amount, label: __("Expected amount (KES)"),
				description: __("Use a decimal point, for example 1250.50. Leave blank for a lookup only.")},
			{fieldtype: "Data", fieldname: "reference", label: __("Expected account reference"),
				description: __("Enter the exact account reference. This check never initiates a payment or posts funds.")},
		],
		primary_action_label: __("Check status"),
		secondary_action_label: __("Cancel"),
		secondary_action: () => dialog.hide(),
		async primary_action(values) {
			dialog.disable_primary_action();
			try {
				const response = await frappe.call({
					method: "weft_mpesa.status_checks.verify_transaction", type: "POST",
					args: {name: frm.doc.name, transaction: values.transaction.trim().toUpperCase(),
						amount: values.amount || "", reference: values.reference || ""},
					freeze: true, freeze_message: __("Requesting status from Safaricom…"),
				});
				dialog.hide();
				frappe.set_route("Form", "Weft Transaction Check", response.message);
			} finally {
				dialog.enable_primary_action();
			}
		},
	});
	dialog.show();
}

frappe.ui.form.on("Weft M-Pesa Account", {
	refresh: renderReconciliation,
});

function renderReconciliation(frm) {
	const summary = frm.fields_dict.sync_summary?.$wrapper.empty();
	const actions = frm.fields_dict.sync_actions?.$wrapper.empty();
	if (!summary || !actions) return;
	const state = frm.doc.__onload?.sync;
	const note = (text) => $("<p>").text(text).appendTo(summary);
	if (frm.is_new() || !state) {
		note(__("Save the M-Pesa account to register for Pull Transactions, sync payments or import statements."));
		return;
	}
	const latest = state.latest;
	note(state.last ? __("Last successful sync through {0} EAT", [state.last]) : __("No successful sync yet."));
	if (latest) {
		$("<button type='button' class='btn btn-link p-0 mb-2'>")
			.text(__("{0} · {1} · {2} new · {3} for review", [latest.source, latest.status, latest.discovered, latest.exceptions]))
			.on("click", () => frappe.set_route("Form", "Weft Reconciliation", latest.name)).appendTo(summary);
	}
	if (state.blocked) note(state.blocked);
	else {
		note(__("Pull registration · {0}", [state.registration || __("No local record")]));
		if (state.manual) note(__("Automatic sync is paused. Set Statement matching to Daily to use it."));
		if (!state.scheduler) note(__("The site scheduler is paused."));
	}
	const button = (label, run, disabled = false) => {
		$("<button type='button' class='btn btn-default btn-sm mr-2 mb-2'>").text(label)
			.prop("disabled", disabled).on("click", run).appendTo(actions);
	};
	const submit = async (method, args = {}) => {
		if (frm.is_dirty()) {
			frappe.msgprint(__("Save the M-Pesa account first."));
			return false;
		}
		const result = await frappe.call({
			method: "weft_mpesa.reconciliation." + method,
			args: {name: frm.doc.name, ...args}, freeze: true,
		});
		if (result.message) {
			await frm.reload_doc();
			frappe.set_route("Form", "Weft Reconciliation", result.message);
			return true;
		}
	};
	button(__("Sync now"), () => submit("sync_now"), !!state.blocked);
	button(__("Import statement"), () => statementDialog(submit));
	button(__("Daily Reconciliation"), () => frappe.set_route("weft-daily-reconciliation", frm.doc.name));
	button(__("Reconciliation history"), () => frappe.set_route("List", "Weft Reconciliation", {paybill: frm.doc.name}));
	const url = frm.doc.__onload.callback_urls?.confirmation;
	if (!state.blocked && state.registration !== "Completed") {
		button(__("Register for Pull Transactions"), () => {
			frappe.prompt([{fieldname: "number", fieldtype: "Data", label: __("Nominated mobile number"), reqd: 1,
				description: __("Enter the Kenyan number linked to this shortcode by Safaricom. We send it once with the saved C2B confirmation URL.")}],
			({number}) => submit("register_pull", {number, revision: frm.doc.revision}),
			__("Register shortcode {0} for Pull Transactions", [frm.doc.shortcode]), __("Register"));
		}, !url);
	}
	$("<p class='text-muted'>").text(__("Request Pull Transactions access in Daraja. Save your credentials and public confirmation URL, register once, then use Sync now. The first pull and each new day check the past 48 hours. Use statements for older activity. Open a run to review its rows. No ledger entries are created.")).appendTo(actions);
}

function statementDialog(submit) {
	const dialog = new frappe.ui.Dialog({
		title: __("Import statement"),
		fields: [
			{fieldname: "start", fieldtype: "Date", label: __("From date"), reqd: 1},
			{fieldname: "end", fieldtype: "Date", label: __("Through date"), reqd: 1},
			{fieldname: "csv", fieldtype: "HTML"}],
		primary_action_label: __("Import statement"),
		async primary_action({start, end}) {
			const file = input.files[0];
			if (!file || file.size > 256000) return frappe.msgprint(__("Choose a UTF-8 CSV file up to 256 KB."));
			if (start > end) return frappe.msgprint(__("From date must be on or before Through date."));
			dialog.disable_primary_action();
			try {
				const content = await file.text();
				if (await submit("import_statement", {content, start, end})) dialog.hide();
			} finally {
				dialog.enable_primary_action();
			}
		},
	});
	const target = dialog.fields_dict.csv.$wrapper;
	$("<p>").text(__("Use one M-Pesa account per file, up to 500 rows. Enter dates as YYYY-MM-DD in Kenya time and signed KES amounts without thousands separators. Use Payment only for completed incoming funds. Other types are Fee, Transfer, Reversal and Other. Omit payer details.")).appendTo(target);
	$("<a download='weft-statement.csv'>").attr("href", "data:text/csv;charset=utf-8,shortcode,code,date,type,amount_kes,reference%0A")
		.text(__("Download CSV template")).appendTo(target);
	const input = $("<input type='file' accept='.csv,text/csv' class='form-control mt-3'>").attr("aria-label", __("Statement CSV")).appendTo(target)[0];
	dialog.show();
}
