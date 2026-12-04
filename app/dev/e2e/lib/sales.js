// Helpers of the section 4 «Продажі» scenarios (scenarios/prd.spec.js):
//   data  — sales documents through the API (preconditions of a scenario; the action under test is done in the browser);
//   registers — movements and balances of the accumulation registers a document wrote;
//   form  — commands of the BeeOne form bar (Створити на підставі, Скасувати проведення, Друк) and the messages of posting.
const { expect } = require("@playwright/test");
const { DATA, refs, make_counterparty, make_contract, make_item } = require("./data");
const { Api } = require("./api");
const { ENV } = require("./env");

const r2 = (x) => Math.round(x * 100) / 100;

// ---------------------------------------------------------------- data

// a counterparty-customer with a contract «З покупцем» and a new item (stock or service) of the tag;
// `stock` > 0 puts that quantity of the item on the warehouse DATA.warehouse (Оприбуткування запасів, 40 грн за одиницю)
async function make_sale(api, tag, { item_type = "stock", stock = 0, cost = 40, stock_date = null, contract = {}, item = {} } = {}) {
	const r = await refs(api);
	const counterparty = await make_counterparty(api, tag);
	const ctr = await make_contract(api, counterparty.name, r.organization, contract);
	const it = await make_item(api, tag, { item_type, ...item });
	const rate = (await api.get_doc("VAT Rate", r.vat_rate)).rate;
	const business_line = (await api.get_doc("HiveFirm Settings", "HiveFirm Settings")).default_business_line;
	const sale = { r, counterparty, contract: ctr, item: it, rate, business_line };
	if (stock) await make_stock(api, sale, stock, cost, sale.item, stock_date);
	return sale;
}

// Оприбуткування запасів (Stock Surplus): `qty` of the item of the sale on the warehouse at `price`
async function make_stock(api, sale, qty, price = 40, item = sale.item, posting_date = null) {
	const { r } = sale;
	const income_item = await api.exists("Income Expense Item", { title: "Лишки при інвентаризації" });
	return api.submit({
		doctype: "Stock Surplus", organization: r.organization, warehouse: r.warehouse, department: r.department, income_item, business_line: sale.business_line,
		...(posting_date ? { posting_date } : {}),
		inventory: [{ item: item.name, qty, uom_doctype: "UOM", uom: r.uom, price, amount: r2(qty * price) }],
	});
}

// a row of a sales document: A2 of docs/продажі/замовлення-покупця.md (price without VAT, VAT on top)
function line(sale, qty, price, extra = {}) {
	const amount = r2(qty * price);
	const vat_amount = r2((amount * sale.rate) / 100);
	return { item: sale.item.name, qty, uom_doctype: "UOM", uom: sale.r.uom, price, amount, vat_rate: sale.r.vat_rate, vat_amount, total: r2(amount + vat_amount), ...extra };
}

function head(sale) {
	const { r } = sale;
	return { organization: r.organization, counterparty: sale.counterparty.name, contract: sale.contract.name, department: r.department, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable" };
}

// Замовлення покупця of the sale: rows [{qty, price, reserve}]; posted unless { post: false }
async function make_order(api, sale, rows, { post = true, state, values = {} } = {}) {
	const reserve = rows.some((x) => x.reserve);
	const doc = {
		doctype: "Customer Order", ...head(sale), order_state: state || sale.r.customer_order_state,
		...(reserve ? { reserve_warehouse: sale.r.warehouse } : {}),
		inventory: rows.map((x) => line(sale, x.qty, x.price, x.reserve ? { reserve: x.reserve } : {})), ...values,
	};
	return post ? api.submit(doc) : api.insert(doc);
}

// Видаткова накладна without an order: rows [{qty, price}]; a draft unless { post: true }
async function make_shipment(api, sale, rows, { post = false, values = {} } = {}) {
	const doc = { doctype: "Sales Shipment", ...head(sale), warehouse: sale.r.warehouse, business_line: sale.business_line, inventory: rows.map((x) => line(sale, x.qty, x.price)), ...values };
	return post ? api.submit(doc) : api.insert(doc);
}

// Видаткова накладна on the basis of the order (the server command of «Створити на підставі»), `qty` of its first row; posted
async function ship_order(api, sale, order, qty) {
	const doc = await api.call("hivefirm.sales.doctype.customer_order.customer_order_basis.make_sales_shipment", { source_name: order.name });
	doc.business_line = doc.business_line || sale.business_line;
	doc.warehouse = doc.warehouse || sale.r.warehouse;
	if (qty !== undefined) Object.assign(doc.inventory[0], line(sale, qty, doc.inventory[0].price, { row_order: doc.inventory[0].row_order }));
	return api.submit(doc);
}

// the values of HiveFirm Settings a scenario changes (as Administrator); returns the old ones to put back
async function set_settings(admin, values) {
	const old = await admin.get_doc("HiveFirm Settings", "HiveFirm Settings");
	await admin.update("HiveFirm Settings", "HiveFirm Settings", values);
	return Object.fromEntries(Object.keys(values).map((k) => [k, old[k] ?? null]));
}

// a user of the test with only these roles (a right a scenario checks is missing for him); returns his REST client
async function user_with_roles(admin, email, roles, password = "E2e-Role-Pass-1") {
	const fields = { first_name: "Користувач", last_name: email.split("@")[0], enabled: 1, user_type: "System User", language: "uk", send_welcome_email: 0 };
	if (!(await admin.exists("User", { name: email }))) await admin.insert({ doctype: "User", email, ...fields });
	await admin.update("User", email, { ...fields, new_password: password, roles: roles.map((role) => ({ role })) });
	return new Api(ENV.url).login(email, password);
}

// ---------------------------------------------------------------- registers

// movements of an accumulation register (Stock, Customer Orders Register, Sales Register, Customer Settlements, Consignment Stock)
function movements(api, doctype, filters) {
	return api.list(doctype, { filters, fields: ["*"], order_by: "creation asc" });
}

// balance of a resource over the movements (the expense is written negative — docs/05-платформа.md, «Знак видатку»)
async function balance(api, doctype, filters, field = "qty") {
	return r2((await movements(api, doctype, filters)).reduce((s, m) => s + (m[field] || 0), 0));
}

// stock of the item on the warehouse DATA.warehouse: { total, free, reserved: {order: qty} }
async function stock(api, sale, item = sale.item) {
	const rows = await movements(api, "Stock", { item: item.name, warehouse: sale.r.warehouse });
	const out = { total: 0, free: 0, reserved: {} };
	for (const m of rows) {
		out.total = r2(out.total + m.qty);
		if (m.customer_order) out.reserved[m.customer_order] = r2((out.reserved[m.customer_order] || 0) + m.qty);
		else out.free = r2(out.free + m.qty);
	}
	return out;
}

// debt of the customer by the contract of the sale (Розрахунки з покупцями: Прихід — борг, Видаток — погашення)
function debt(api, sale) {
	return balance(api, "Customer Settlements", { counterparty: sale.counterparty.name, contract: sale.contract.name }, "amount");
}

// ---------------------------------------------------------------- form commands

// a command of the form bar by its id: post, save, unpost, basis, movements, print, more, …
function form_button(desk, cmd, scope = desk.active()) {
	return scope.locator(`.bf-bar [data-bf-cmd="${cmd}"]`).filter({ visible: true }).first();
}

// «Друк» of the form: the icon always opens the submenu of the print forms, even for one form; the chosen one opens the
// print preview of the document (without the panel of the form, language and letterhead). `label` — the name of the form
// as in docs (the first one when omitted); returns the names of the forms of the submenu
async function open_print(desk, doctype, name, label, button = form_button(desk, "print")) {
	await button.click();
	const items = desk.page.locator('.bo-pop[role="menu"] .bo-menu-item').filter({ visible: true });
	await expect(items.first(), "підменю друкованих форм").toBeVisible();
	const names = (await items.allInnerTexts()).map((x) => x.trim());
	await (label ? items.filter({ hasText: label }).first() : items.first()).click();
	const esc = (x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
	await expect(desk.active()).toHaveAttribute("data-key", new RegExp(`^print/${esc(doctype)}/${esc(name)}`));
	return names;
}

// «Створити на підставі» → the document with this label; returns the window of the new form
async function create_on_basis(desk, label) {
	const before = await desk.active().getAttribute("data-key");
	await form_button(desk, "basis").click();
	await desk.page.locator(".bo-menu-item").filter({ visible: true }).filter({ hasText: new RegExp(`^\\s*${label}\\s*$`) }).first().click();
	await expect.poll(() => desk.active().getAttribute("data-key"), { message: `нова форма «${label}»` }).not.toBe(before);
	await desk.form_ready();
	return desk.active();
}

// the texts of the messages shown now: dialogs, alerts, the sheet of the shell
function messages(page) {
	return page.evaluate(() =>
		[...document.querySelectorAll(".modal.show .modal-body, .modal.show .msgprint, .bo-sheet, .alert-container .alert, .frappe-toast, .bo-toast")]
			.filter((e) => e.offsetParent || e.getClientRects().length)
			.map((e) => e.innerText.replace(/\s+/g, " ").trim())
			.filter(Boolean)
	);
}

// closes the message dialogs (Esc / their close button)
async function close_messages(page) {
	for (let i = 0; i < 3; i++) {
		const close = page.locator(".modal.show .btn-modal-close, .modal.show [data-dismiss=modal]").filter({ visible: true }).first();
		if (!(await close.count())) break;
		await close.click().catch(() => {});
		await page.waitForTimeout(300);
	}
}

// «Провести» that the server may refuse: { posted, messages } — the messages shown after the click (error or warning)
async function try_post(desk) {
	const page = desk.page;
	// a posted document is posted again in place («Провести» = repost_post)
	const posted_before = await page.evaluate(() => cur_frm.doc.docstatus === 1);
	await form_button(desk, posted_before ? "repost_post" : "post").click();
	const yes = page.locator(".modal.show .btn-primary, .bo-sheet .bo-btn--primary").filter({ visible: true }).first();
	let shown = [];
	await expect
		.poll(async () => {
			shown = await messages(page);
			// posted: docstatus 1 and the form saved (a posted document posted again: not dirty any more)
			const posted = await page.evaluate(() => cur_frm.doc.docstatus === 1 && !cur_frm.is_dirty());
			// the question before posting («Провести?») is answered; a message of the server ends the wait
			if (!posted && !shown.length && (await yes.isVisible().catch(() => false))) await yes.click().catch(() => {});
			return posted || shown.length > 0;
		}, { timeout: 30000, message: "проведення: документ проведено або показано повідомлення" })
		.toBe(true);
	await desk.idle();
	return { posted: await page.evaluate(() => cur_frm.doc.docstatus === 1), messages: await messages(page) };
}

// the tab of the form that holds the field becomes current (fields of a form are spread over its tabs)
async function goto_field(desk, fieldname, scope = desk.active()) {
	if (await desk.field(fieldname, scope).isVisible().catch(() => false)) return;
	// Check if field is in details dialog ("Ціни і валюта")
	const in_details = await desk.page.evaluate((fn) => {
		if (window.cur_frm && window.beeone?.form?.spec) {
			const spec = beeone.form.spec(cur_frm);
			if ((spec.details?.fields || []).includes(fn)) {
				beeone.form.open_details(cur_frm);
				return true;
			}
		}
		return false;
	}, fieldname);
	if (in_details) {
		await desk.idle();
		if (await desk.field(fieldname).isVisible().catch(() => false)) return;
	}
	await desk.close_details();
	const tabs = scope.getByRole("tab").filter({ visible: true });
	for (let i = 0; i < (await tabs.count()); i++) {
		await tabs.nth(i).click();
		if (await desk.field(fieldname, scope).isVisible().catch(() => false)) return;
	}
	throw new Error(`поле ${fieldname} не знайдено на вкладках форми`);
}

// a Link field on whatever tab it is
async function fill_link_field(desk, fieldname, text) {
	await goto_field(desk, fieldname);
	await desk.fill_link(fieldname, text);
	await desk.idle();
	// If details dialog is open and the field was inside it, close it so tabs/grid are accessible
	await desk.close_details();
	await desk.idle();
}

// the values the form had to fill by «При зміні» and did not: set in the form model (frappe.model.set_value),
// so that a scenario goes on past a defect already marked with expect.soft (header: {field: value}, rows: [{field: value}])
async function set_model(page, { header = {}, table = "inventory", rows = [] } = {}) {
	await page.evaluate(
		async ([header, table, rows]) => {
			for (const [k, v] of Object.entries(header)) {
				if (cur_frm.doc[k] !== v) await frappe.model.set_value(cur_frm.doctype, cur_frm.doc.name, k, v);
				cur_frm.refresh_field(k);
			}
			for (const [i, values] of rows.entries()) {
				const row = cur_frm.doc[table][i];
				for (const [k, v] of Object.entries(values)) if (row[k] !== v) await frappe.model.set_value(row.doctype, row.name, k, v);
			}
			cur_frm.refresh_fields();
			const box = document.querySelector(".bf-dt-box .bf-dt-input");
			if (box && (header.posting_date || header.posting_time)) {
				if (window.beeone?.form?.dt_text && window.beeone?.form?.dt_layout) {
					box.value = beeone.form.dt_text(beeone.form.dt_layout(), cur_frm.doc.posting_date, cur_frm.doc.posting_time);
				}
			}
		},
		[header, table, rows]
	);
}

// a query report with these filters (set all at once, then refreshed); returns the rows the report shows
async function report(desk, name, filters = {}) {
	const page = desk.page;
	// the filters go to the report as route options: it is formed with them at once
	await page.evaluate((f) => (frappe.route_options = Object.keys(f).length ? { ...f } : null), filters);
	await desk.open_route(["query-report", name]);
	await page.waitForFunction((n) => window.frappe && frappe.query_report && frappe.query_report.report_name === n && frappe.query_report.filters && frappe.query_report.filters.length, name, { timeout: 60000 });
	await desk.idle();
	if (Object.keys(filters).length) {
		// an already opened report window keeps its filters: set them again (the promises of the report are not awaited:
		// a report the server refuses never resolves them)
		await page.evaluate(async (f) => {
			await frappe.query_report.set_filter_value(f);
		}, filters);
		await page.waitForTimeout(500);
		await page.evaluate(() => {
			frappe.query_report.refresh();
		});
	}
	// the report is formed, or the server refused it with a message
	await expect
		.poll(async () => (await page.evaluate(() => !frappe.query_report.is_loading)) || (await messages(page)).length > 0, { timeout: 60000, message: `звіт «${name}» сформовано` })
		.toBe(true);
	await page.waitForTimeout(300);
	return page.evaluate(() => JSON.parse(JSON.stringify(frappe.query_report.data || [])));
}

// a filter value of the opened report
function report_filter(page, fieldname) {
	return page.evaluate((f) => frappe.query_report.get_filter_value(f) ?? null, fieldname);
}

// first day of the current month and today, YYYY-MM-DD (Kyiv)
function month_period() {
	const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Kyiv" });
	return { from: today.slice(0, 8) + "01", to: today };
}

// value of a form field shown to the user (text of the control)
function shown_value(desk, fieldname) {
	return desk.field(fieldname).evaluate((el) => (el.querySelector("input, select, textarea")?.value || el.querySelector(".control-value, .like-disabled-input")?.innerText || "").trim());
}

module.exports = {
	r2, make_sale, make_stock, line, make_order, make_shipment, ship_order, set_settings, user_with_roles, movements, balance, stock, debt,
	form_button, open_print, create_on_basis, messages, close_messages, try_post, goto_field, fill_link_field, set_model, report, report_filter, month_period, shown_value, DATA,
};
