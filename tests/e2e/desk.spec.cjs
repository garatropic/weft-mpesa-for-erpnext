const { test, expect } = require("@playwright/test");
const fs = require("node:fs");
const seed = require("/seed.json");
const baseURL = "http://127.0.0.1:8000";
test.use({ baseURL, viewport: { width: 1500, height: 1000 } });

async function fixture(action) {
	fs.writeFileSync("/control/pending", action);
	fs.renameSync("/control/pending", "/control/request");
	await expect.poll(() => fs.existsSync("/control/response"), { timeout: 30000 }).toBeTruthy();
	const data = fs.readFileSync("/control/response", "utf8");
	fs.unlinkSync("/control/response");
	return JSON.parse(data);
}

async function login(page, review = false) {
	const login = await page.request.post("/api/method/login", {
		form: review
			? { usr: "reviewdesk@example.com", pwd: "desk-test-only" }
			: { usr: "Administrator", pwd: "smoke-admin-only" },
	});
	expect(login.ok()).toBeTruthy();
	await page.goto("/app", { waitUntil: "domcontentloaded" });
	await page.waitForFunction(() => window.frappe?.boot?.user && frappe.set_route, null, {
		timeout: 30000,
	});
}

async function open(page, kind, name) {
	await page.evaluate(
		([kind, name]) => {
			frappe.set_route("Form", kind, name);
		},
		[kind, name],
	);
	await waitForForm(page, kind, name);
}

async function waitForForm(page, kind, name) {
	await page.waitForFunction(
		([kind, name]) => window.cur_frm?.doc?.name === name && cur_frm.doctype === kind,
		[kind, name],
		{ timeout: 25000 },
	);
	await expect(page.locator(".page-container:visible .form-layout").first()).toBeVisible({
		timeout: 15000,
	});
}

async function call(page, method, args) {
	return page.evaluate(
		async ({ method, args }) => {
			const result = await frappe.call({ method, args, type: "POST" });
			return result.message;
		},
		{ method, args },
	);
}

async function field(page, key, value) {
	await expect
		.poll(() => page.evaluate((k) => cur_frm.doc[k], key), { timeout: 15000 })
		.toBe(value);
}

async function send(page, amount) {
	await page
		.getByText("STK Push", { exact: true })
		.filter({ visible: true })
		.first()
		.click({ timeout: 15000 });
	const dialog = page.locator(".modal:visible").last();
	await dialog.locator('[data-fieldname="amount"] input:visible').fill(String(amount));
	await dialog.locator('[data-fieldname="phone"] input:visible').fill("0700000000");
	const saved = page.waitForResponse((r) => /invoice_prompt.send|stk.request/.test(r.url()), {
		timeout: 15000,
	});
	await dialog.getByRole("button", { name: "Send prompt" }).click();
	expect((await saved).ok()).toBeTruthy();
	await expect(dialog).toBeHidden();
}

test.beforeEach(async ({ page }) => {
	page.setDefaultTimeout(15000);
});
test("invoice retains its balance until independent evidence", async ({ page }) => {
	await login(page);
	await open(page, "Sales Invoice", seed.invoice);
	await send(page, 6000);
	await page.evaluate(() => cur_frm.reload_doc());
	await field(page, "outstanding_amount", 10000);
	await fixture("invoice");
	await page.reload({ waitUntil: "domcontentloaded" });
	await open(page, "Sales Invoice", seed.invoice);
	await field(page, "outstanding_amount", 4000);
});

test("Paybill settings require a second reviewer", async ({ page, browser }) => {
	await login(page);
	await open(page, "Weft M-Pesa Account", seed.account);
	await page.evaluate(async () => {
		await cur_frm.set_value("customer_accounts", "FIFO");
		cur_frm.save();
	});
	await page.getByRole("button", { name: "Request approval", exact: true }).click();
	await page.waitForFunction(() => cur_frm.doc.pending_review);
	const reviewer = await browser.newPage({ baseURL });
	reviewer.setDefaultTimeout(15000);
	try {
		await login(reviewer, true);
		await open(reviewer, "Weft M-Pesa Account", seed.account);
		await reviewer
			.getByText("Review changes", { exact: true })
			.filter({ visible: true })
			.first()
			.click();
		await reviewer.getByRole("button", { name: "Approve changes" }).click();
		await field(reviewer, "customer_accounts", "FIFO");
	} finally {
		await reviewer.close();
	}
});

test("order deposit reduces the submitted invoice", async ({ page }) => {
	await login(page);
	await open(page, "Sales Order", seed.order);
	await send(page, 200);
	await fixture("order");
	await page.evaluate(() => cur_frm.reload_doc());
	await field(page, "advance_paid", 200);
	const doc = await call(
		page,
		"erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice",
		{ source_name: seed.order },
	);
	doc.allocate_advances_automatically = 1;
	const draft = await call(page, "frappe.client.insert", { doc });
	await open(page, "Sales Invoice", draft.name);
	await call(page, "frappe.client.submit", { doc: draft });
	await page.evaluate(() => cur_frm.reload_doc());
	await field(page, "outstanding_amount", 300);
});

test("POS receipt funds one submitted sale", async ({ page }) => {
	const { receipt, ...sale } = await fixture("pos");
	await login(page);
	await open(page, sale.kind, sale.sale);
	const held = await call(page, "weft_mpesa.api.v1.payments.reserve", {
		...sale,
		receipt,
		code: "TESTCODE12",
		idempotency_key: "browser-reserve",
	});
	await call(page, "weft_mpesa.api.v1.payments.match", {
		...sale,
		reservation: receipt,
		generation: held.generation,
		idempotency_key: "browser-match",
	});
	const doc = await call(page, "frappe.client.get", { doctype: sale.kind, name: sale.sale });
	await call(page, "frappe.client.submit", { doc });
	await page.evaluate(() => cur_frm.reload_doc());
	await field(page, "docstatus", 1);
	await field(page, "outstanding_amount", 0);
});

test("reconciliation clears an exception after verification", async ({ page }) => {
	await login(page);
	async function reconcile() {
		await open(page, "Weft M-Pesa Account", seed.bank);
		await page.getByRole("button", { name: "Import statement", exact: true }).first().click();
		await page.waitForFunction(() => window.cur_dialog?.fields_dict?.csv);
		await page.evaluate(async () => {
			await cur_dialog.set_value("start", "2026-01-01");
			await cur_dialog.set_value("end", "2026-01-01");
		});
		await page
			.getByLabel("Statement CSV")
			.filter({ visible: true })
			.setInputFiles({ name: "payments.csv", mimeType: "text/csv", buffer: Buffer.from(seed.csv) });
		const response = page.waitForResponse((r) =>
			r.url().includes("weft_mpesa.reconciliation.import_statement"),
		);
		await page
			.locator(".modal:visible")
			.getByRole("button", { name: "Import statement", exact: true })
			.click();
		const imported = await response;
		expect(imported.ok()).toBeTruthy();
		const { message: run } = await imported.json();
		expect(run).toBeTruthy();
		// Desk reloads the account before routing. A second navigation can race the reload.
		await waitForForm(page, "Weft Reconciliation", run);
		await expect(page.getByLabel("Statement CSV").filter({ visible: true })).toHaveCount(0);
	}
	await reconcile();
	await field(page, "exceptions", 1);
	await fixture("bank");
	await reconcile();
	await field(page, "exceptions", 0);
});

test("refund needs independent proof before reducing credit", async ({ page, browser }) => {
	const { receipt, entry, proof, day } = await fixture("refund");
	await login(page);
	await open(page, "Payment Entry", entry);
	await field(page, "unallocated_amount", 200);
	const api = "weft_mpesa.finance.desk.";
	const mobile = "254700000001";
	const result = await call(page, api + "submit", {
		operation: "refund",
		receipt,
		key: "browser-refund",
		data: { amount: "120", reason: "Overpayment", evidence: proof, destination: mobile },
	});
	const request = { operation: "refund", name: result.request_id };
	async function act(actor, action, data = {}) {
		const { revision } = await call(actor, api + "state", request);
		await call(actor, api + "transition", {
			...request,
			revision,
			action,
			data: JSON.stringify(data),
		});
	}
	const reviewer = await browser.newPage({ baseURL });
	reviewer.setDefaultTimeout(15000);
	try {
		await login(reviewer, true);
		await open(reviewer, "Weft Refund Request", request.name);
		await reviewer.getByText("Approve", { exact: true }).filter({ visible: true }).first().click();
		await reviewer
			.getByRole("button", { name: "Yes", exact: true })
			.filter({ visible: true })
			.last()
			.click();
		await field(reviewer, "status", "Approved");
		await act(reviewer, "Confirm recipient", { number: mobile, proof });
		await act(page, "Start execution", { recipient: mobile });
		const report = { code: "WEBRETURN1", event_date: day };
		await act(page, "Report transfer", report);
		await page.evaluate(() => cur_frm.reload_doc());
		await field(page, "unallocated_amount", 200);
		await act(reviewer, "Verify", {
			...report,
			proof,
			original: "FINPAY1",
			shortcode: "765433",
			amount: "120",
			kind: "Weft Refund Request",
			recipient: mobile,
			payer: mobile,
		});
		await reviewer.evaluate(() => cur_frm.reload_doc());
		await field(reviewer, "status", "Completed");
		await page.evaluate(() => cur_frm.reload_doc());
		await field(page, "unallocated_amount", 80);
	} finally {
		await reviewer.close();
	}
});

test("customer link shows the request cap on mobile",async ({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto("/weft_pay#"+seed.token);
 await expect(page.locator("#weft-pay [name=amount]")).toHaveValue("300",{timeout:15000});
 await expect(page.getByRole("button",{name:"Send prompt"})).toBeVisible();
 await expect(page.locator("[data-summary]")).toContainText("500");
});

test("manager can drill into the account portfolio and analytics",async({page})=>{
 await login(page);
 for(const name of ["weft-operations","weft-analytics"]){
  await page.evaluate(name=>frappe.set_route(name),name);
  await page.waitForFunction(name=>frappe.pages[name]?.wrapper?.page?.fields_dict?.company,name);
  await page.evaluate(({name,company})=>frappe.pages[name].wrapper.page.fields_dict.company.set_value(company),{name,company:seed.company});
  if(name==="weft-operations"){
    await expect(page.getByRole("button",{name:"876543",exact:true})).toBeVisible();
  }else{
    await expect(page.getByRole("button",{name:"M-Pesa Collections Summary",exact:true})).toBeVisible();
  }
 }
});
