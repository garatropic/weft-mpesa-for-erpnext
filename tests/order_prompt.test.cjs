// Run the actual Desk handler with a synthetic form and no provider connection.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

test("correctable errors preserve the dialog and uncertain requests retain their key", async () => {
	let refresh, open, dialog, error, reloads = 0, sequence = 0;
	const sent = [];
	const messages = [];
	const frm = {
		doc: { name: "TEST-ORDER", docstatus: 1, currency: "KES" },
		add_custom_button(label, action) {
			if (label === "STK Push") open = action;
		},
		reload_doc() { reloads++; },
	};
	class Dialog {
		constructor(options) { this.submit = options.primary_action; }
		get_value() { return "TEST"; }
		set_value() {}
		show() { dialog = this; }
		hide() { this.hidden = true; }
		disable_primary_action() { this.disabled = true; }
		enable_primary_action() { this.disabled = false; }
	}
	const frappe = {
		ui: { Dialog, form: { on: (_, handlers) => { refresh = handlers.refresh; } } },
		msgprint: message => messages.push(message),
		show_alert() {},
		async call({ method, args }) {
			if (method.endsWith("order_history")) return { message: [] };
			if (method.endsWith("list_available"))
				return { message: [{ account: "TEST", maximum: 500, can_prompt: true }] };
			sent.push(args.idempotency_key);
			if (error) throw error;
			return { message: { request_id: "TEST-REQUEST" } };
		},
	};
	runInNewContext(readFileSync("weft_mpesa/public/js/order_prompt.js", "utf8"), {
		frappe, __: text => text, crypto: { randomUUID: () => String(++sequence) },
	});
	const values = { account: "TEST", amount: 200, phone: "invalid" };
	await refresh(frm);
	open();
	error = { responseJSON: { exc_type: "ValidationError" } };
	await dialog.submit(values);
	assert.equal(dialog.disabled, false);
	assert.ok(!dialog.hidden);
	assert.equal(reloads, 0);
	await dialog.submit(values);
	assert.equal(sent[0], sent[1]);

	values.phone = "0700000000";
	error = new Error("connection lost");
	await dialog.submit(values);
	assert.notEqual(sent[1], sent[2]);
	assert.match(messages.at(-1), /STK history/);
	assert.equal(reloads, 1);
	assert.equal(sent.length, 3);
	await refresh(frm);
	open();
	error = null;
	await dialog.submit(values);
	assert.equal(sent[2], sent[3]);
	assert.ok(dialog.hidden);
	assert.equal(reloads, 2);
});
