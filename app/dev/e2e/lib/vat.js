// Helpers of the sections 9 «ПДВ» and 13 «Звітність до ДПС» (scenarios/pdv.spec.js, scenarios/zvt.spec.js):
//   world     — a VAT payer organization of the test with its policy, a buyer with a TIN, a contract, an item and stock;
//   documents — shipment, prepayment, tax invoice, incoming invoice, adjustment through the API (preconditions);
//   registers — rows of «ПДВ: перша подія / податкові зобов'язання / податковий кредит» by registrar.
// Added to the framework (lib/) only: nothing of the existing helpers is changed.
const { Api } = require("./api");
const { ENV } = require("./env");
const { refs, make_counterparty, make_contract, make_item, make_organization, goods_row, today, round2, moves } = require("./data");
const { make_stock, set_settings } = require("./sales");
const { money_refs, make_bank_account, post_bank_receipt } = require("./money");

const admin_api = () => new Api(ENV.url).login("Administrator", ENV.admin_password);

// the functional option «Вести облік ПДВ» is on for the scenarios of the file (returns the function that puts it back)
async function vat_accounting_on(admin) {
	const old = await set_settings(admin, { use_vat_accounting: 1 });
	return () => admin.update("HiveFirm Settings", "HiveFirm Settings", old);
}

// a unique 12-digit TIN (the site refuses a second organization or counterparty with the same TIN)
let tin_seq = 0;
function tin() {
	tin_seq += 1;
	return String(100000000000 + ((Date.now() * 7 + tin_seq * 1013) % 899999999999)).padStart(12, "0");
}

// the element «8471300000» of the UKTZED classifier (10 digits is an element; its group «8471» is made first if there is none)
async function insert_customs(admin) {
	let group = (await admin.list("Customs Code", { filters: { customs_code: "8471" }, fields: ["name"] }))[0];
	if (!group) group = await admin.insert({ doctype: "Customs Code", customs_code: "8471", customs_name: "Машини обчислювальні", is_group: 1 });
	return admin.insert({ doctype: "Customs Code", customs_code: "8471300000", customs_name: "Машини обчислювальні портативні", parent_code: group.name });
}

// the world of a VAT scenario: a payer organization (accounting policy `vat_payer`, monthly return, TIN), a buyer with a TIN,
// the contract «З покупцем», a stock item with `stock` pieces on the warehouse (40 грн each)
async function make_vat_world(api, admin, tag, { stock = 10, buyer_tin = true, vat_payer = true } = {}) {
	const r = await refs(api);
	const org = await make_organization(admin, tag);
	await admin.update("Organization", org.name, { vat_number: tin() });
	for (const p of await admin.list("Accounting Policy", { filters: { organization: org.name }, fields: ["name"] })) {
		await admin.update("Accounting Policy", p.name, { vat_payer: vat_payer ? 1 : 0, vat_return_periodicity: "month" });
	}
	const buyer = await make_counterparty(api, tag, { full_name: `Покупець ${tag}`, ...(buyer_tin ? { itn: tin() } : {}) });
	const contract = await make_contract(api, buyer.name, org.name);
	const item = await make_item(api, tag);
	// the UKTZED code of the item card (docs/номенклатура/номенклатура.md): the tax invoice takes it into the row
	const customs = (await admin.list("Customs Code", { filters: { customs_code: "8471300000" }, fields: ["name"] }))[0] || (await insert_customs(admin));
	await admin.update("Item", item.name, { customs_code: customs.name });
	const business_line = (await api.get_doc("HiveFirm Settings", "HiveFirm Settings")).default_business_line;
	const w = { r: { ...r, organization: org.name }, org, buyer, contract, item, business_line, tag };
	if (stock) await make_stock(api, w, stock, 40, item);
	return w;
}

// a posted Sales Shipment (sale) of the world: rows [{ qty, price }] of the world's item
function ship(api, w, rows, values = {}) {
	return api.submit({
		doctype: "Sales Shipment", operation_kind: "sale", organization: w.org.name, counterparty: w.buyer.name, contract: w.contract.name, warehouse: w.r.warehouse,
		department: w.r.department, business_line: w.business_line, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable",
		inventory: rows.map((x) => ({ ...goods_row(w.r, w.item.name, x.qty, x.price), stock_owner: "own" })), ...values,
	});
}

// a posted Bank Receipt «Оплата від покупця» of the world's buyer (an advance, VAT inside the amount): the first event «Оплата»
async function prepay(api, admin, w, amount, values = {}) {
	const m = await money_refs(api);
	const account = await make_bank_account(admin, w.tag, { owner: w.org.name });
	return post_bank_receipt(api, { ...m, organization: w.org.name }, account.name, w.buyer, [{ contract: w.contract.name, amount, extra: { settlement_type: "advance" } }], values);
}

// a posted Tax Invoice of a shipment: the rows of the base «as the form fills them» + description and UKTZED code
// (the invoice is filled by the server method of «Створити на підставі»)
// `registered`: the invoice is saved already «Зареєстровано в ЄРПН» (number, date) and posted by the server method, as the invoice
// can reach this state only by the receipt of the ERPN exchange, not by an edit (docs/пдв/податкова-накладна.md, «Статуси»)
async function make_tax_invoice(api, w, base_type, base, { uktzed = "8471", post = true, registered = false, values = {} } = {}) {
	const method = base_type === "Sales Shipment" ? "hivefirm.sales.doctype.sales_shipment.sales_shipment_basis_docs.make_tax_invoice" : null;
	const doc = await api.call(method, { source_name: base });
	const rows = doc.items.map((x) => ({
		item_description: "Товар E2E", uktzed_code: uktzed, uom: x.uom, qty: x.qty, price: x.price, vat_rate: x.vat_rate, base: x.base, vat_amount: x.vat_amount,
		total: round2(x.base + x.vat_amount), source_row: x.source_row || 1, event_document_type: base_type, event_document: base,
	}));
	const fields = { ...doc, items: rows, invoice_date: undefined, first_event_kind: "goods_shipment", buyer_tin: w.buyer.itn, buyer_name: w.buyer.full_name, ...values };
	delete fields.__islocal;
	delete fields.__unsaved;
	if (registered) {
		Object.assign(fields, { erpn_status: "registered", erpn_reg_number: `${Date.now() % 1e9}`, erpn_reg_date: `${today()} 10:00:00`, ...values });
		const saved = await api.insert(fields);
		if (post) await api.call("run_doc_method", { method: "submit", dt: "Tax Invoice", dn: saved.name });
		return api.get_doc("Tax Invoice", saved.name);
	}
	return post ? api.submit(fields) : api.insert(fields);
}

// rows of a register of «ПДВ» written by the registrar (sorted by line)
const reg = (api, register, registrar) => moves(api, register, registrar);

// the sum of a resource of a register by filters
async function reg_sum(api, register, filters, resource) {
	const rows = await api.list(register, { filters, fields: [resource] });
	return round2(rows.reduce((s, x) => s + (Number(x[resource]) || 0), 0));
}

// a query report with filters as the user opens it, for a report the server may fail to run (no `execute`): the rows the report shows
// after the filters are set, or [] when it shows none; `desk.report` waits for the end of loading, which never comes after a server error
async function report_or_empty(desk, name, filters = {}, wait = 4000) {
	await desk.open_route(["query-report", name]);
	await desk.page.waitForFunction((n) => window.frappe && frappe.query_report && frappe.query_report.report_name === n, name);
	for (const [key, value] of Object.entries(filters)) await desk.page.evaluate(([k, v]) => frappe.query_report.set_filter_value(k, v), [key, value]);
	await desk.page.waitForTimeout(wait);
	return desk.page.evaluate(() => JSON.parse(JSON.stringify((frappe.query_report && frappe.query_report.data) || [])));
}

// a sole proprietor (ФОП) with the accounting policy of the tax system from 01.01.2026 and a bank account; `rows` of the Tax Book are written by
// the posted money documents (the book is not edited by hand): bank receipts [{ amount, date }] of a new buyer
async function make_fop(api, admin, tag, { tax_system = "simplified_3", receipts = [] } = {}) {
	const org = await admin.insert({
		doctype: "Organization", title: `ФОП ${tag}`, full_name: `ФОП ${tag}`, legal_entity_kind: "individual_entrepreneur", legal_address: "м. Київ, вул. Тестова, 3",
		activity_start_date: "2025-01-01", proprietor_name: "Іваненко Іван Іванович", rnokpp: require("./money").rnokpp(100000000 + Math.floor(Math.random() * 800000000)),
	});
	await admin.insert({
		doctype: "Accounting Policy", organization: org.name, valid_from: "2026-01-01", tax_system, single_tax_rate: tax_system === "general" ? 0 : 5,
		cost_method: "average_month", ssc_self_payer: 1, ssc_base_kind: "minimum",
	});
	const buyer = await make_counterparty(api, tag, { itn: tin() });
	const contract = await make_contract(api, buyer.name, org.name);
	const w = { r: {}, org, buyer, contract, tag };
	for (const x of receipts) await prepay(api, admin, w, x.amount, { posting_date: x.date });
	return w;
}

module.exports = { report_or_empty, make_fop, admin_api, vat_accounting_on, tin, make_vat_world, ship, prepay, make_tax_invoice, reg, reg_sum, today, round2 };
