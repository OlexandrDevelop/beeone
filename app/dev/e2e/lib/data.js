// Test data of the scenarios through the REST API.
// DATA: the reference records prepare.js makes (found by these names, never by what the site happens to hold).
// make_*: new records with the unique tag of the test (fixture `tag`), so scenarios are independent and repeatable.
const DATA = {
	organization: "ТОВ E2E Тест",
	warehouse: "Склад E2E",
	department: "Підрозділ E2E",
	cash_box: "Каса E2E",
	bank_mfo: "300001",
	bank_account: "Поточний рахунок E2E",
};

// names of the reference records on the site: {organization, warehouse, department, cash_box, vat_rate, customer_order_state, uom}
async function refs(api) {
	const one = async (doctype, filters) => (await api.exists(doctype, filters)) || null;
	const settings = await api.get_doc("HiveFirm Settings", "HiveFirm Settings").catch(() => ({}));
	return {
		organization: await one("Organization", { title: DATA.organization }),
		warehouse: await one("Business Unit", { title: DATA.warehouse }),
		department: await one("Business Unit", { title: DATA.department }),
		cash_box: await one("Cash Box", { title: DATA.cash_box }),
		vat_rate: settings.default_vat_rate || (await one("VAT Rate", { rate: 20 })),
		customer_order_state: settings.new_customer_order_state,
		uom: await one("UOM", {}),
	};
}

async function make_counterparty(api, tag, values = {}) {
	return api.insert({ doctype: "Counterparty", counterparty_name: `Контрагент ${tag}`, is_group: 0, counterparty_kind: "legal_entity", is_customer: 1, ...values });
}

async function make_counterparty_group(api, tag, values = {}) {
	return make_counterparty(api, tag, { counterparty_name: `Група ${tag}`, is_group: 1, ...values });
}

async function make_contract(api, counterparty, organization, values = {}) {
	return api.insert({
		doctype: "Counterparty Contract", counterparty, organization, contract_kind: "with_customer",
		contract_date: "2026-01-01", settlement_currency: "UAH", settlement_mode: "by_contract", ...values,
	});
}

async function make_item(api, tag, values = {}) {
	const r = await refs(api);
	return api.insert({ doctype: "Item", item_name: `Товар ${tag}`, item_type: "stock", stock_uom: r.uom, vat_rate: r.vat_rate, ...values });
}

// a draft Customer Order of a new counterparty with `rows` rows of one new item
async function make_customer_order(api, tag, { rows = 1, qty = 1, price = 100 } = {}) {
	const r = await refs(api);
	const cp = await make_counterparty(api, tag);
	const contract = await make_contract(api, cp.name, r.organization);
	const item = await make_item(api, tag);
	const rate = (await api.get_doc("VAT Rate", r.vat_rate)).rate;
	const amount = qty * price;
	const vat = Math.round(amount * rate) / 100;
	const line = { item: item.name, qty, uom_doctype: "UOM", uom: r.uom, price, amount, vat_rate: r.vat_rate, vat_amount: vat, total: amount + vat };
	const order = await api.insert({
		doctype: "Customer Order", counterparty: cp.name, contract: contract.name, organization: r.organization, department: r.department, order_state: r.customer_order_state, currency: "UAH",
		exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable", inventory: Array.from({ length: rows }, () => ({ ...line })),
	});
	return { order, counterparty: cp, contract, item };
}

module.exports = { DATA, refs, make_counterparty, make_counterparty_group, make_contract, make_item, make_customer_order };

// ---------------------------------------------------------------- purchases and stock (sections 5, 6)

// a supplier of the test with its contract «З постачальником»: { counterparty, contract }
async function make_supplier(api, tag, values = {}) {
	const r = await refs(api);
	const counterparty = await make_counterparty(api, tag, { counterparty_name: `Постачальник ${tag}`, is_customer: 0, is_supplier: 1, ...values });
	const contract = await make_contract(api, counterparty.name, r.organization, { contract_kind: "with_supplier" });
	return { counterparty, contract };
}

// a warehouse of the test (Business Unit «Склад»)
async function make_warehouse(api, tag, values = {}) {
	return api.insert({ doctype: "Business Unit", title: `Склад ${tag}`, unit_type: "warehouse", ...values });
}

// a row of a purchase/sales table: amount, VAT 20 % on top, total (А2з: amount = qty × price, VAT = amount × r / 100)
function goods_row(r, item, qty, price, values = {}) {
	const amount = round2(qty * price);
	const vat_amount = round2((amount * 20) / 100);
	return { item, qty, uom_doctype: "UOM", uom: r.uom, conversion_factor: 1, price, amount, vat_rate: r.vat_rate, vat_amount, total: round2(amount + vat_amount), ...values };
}

// a posted Purchase Receipt of the supplier: rows [{ item, qty, price }] on the warehouse (DATA warehouse by default)
async function post_purchase_receipt(api, tag, supplier, rows, values = {}) {
	const r = await refs(api);
	const inventory = rows.map((x) => goods_row(r, x.item, x.qty, x.price));
	return api.submit({
		doctype: "Purchase Receipt", operation_kind: "from_supplier", organization: r.organization, counterparty: supplier.counterparty.name, contract: supplier.contract.name,
		supplier_number: `ПН-${tag}`, supplier_date: today(), warehouse: r.warehouse, department: r.department, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1,
		vat_taxation: "taxable", inventory, ...values,
	});
}

// a posted Sales Shipment (sale) of a new customer: rows [{ item, qty, price }] from the warehouse (DATA warehouse by default)
async function post_sales_shipment(api, tag, rows, values = {}) {
	const r = await refs(api);
	const settings = await api.get_doc("HiveFirm Settings", "HiveFirm Settings");
	const customer = await make_counterparty(api, `${tag}-К`, { counterparty_name: `Покупець ${tag}` });
	const contract = await make_contract(api, customer.name, values.organization || r.organization);
	return api.submit({
		doctype: "Sales Shipment", operation_kind: "sale", organization: r.organization, counterparty: customer.name, contract: contract.name, warehouse: r.warehouse,
		department: r.department, business_line: settings.default_business_line, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable",
		inventory: rows.map((x) => ({ ...goods_row(r, x.item, x.qty, x.price), stock_owner: "own" })), ...values,
	});
}

// an organization of the test (legal entity) whose accounting policy has this cost method from 01.01.2026
// (a new organization has no documents yet, so its policy may be set; made by Administrator)
async function make_organization(admin, tag, cost_method = "average_month") {
	const org = await admin.insert({
		doctype: "Organization", title: `ТОВ ${tag}`, full_name: `Товариство з обмеженою відповідальністю «${tag}»`, legal_entity_kind: "legal_entity",
		edrpou: edrpou(1000000 + Math.floor(Math.random() * 1999999)), legal_address: "м. Київ, вул. Тестова, 2",
	});
	const policies = await admin.list("Accounting Policy", { filters: { organization: org.name }, fields: ["name"] });
	// the first policy of a new organization is made from the first day of the current month: it starts with the year, as the policy of the test organization
	for (const p of policies) await admin.update("Accounting Policy", p.name, { cost_method, valid_from: "2026-01-01" });
	if (!policies.length) await admin.insert({ doctype: "Accounting Policy", organization: org.name, valid_from: "2026-01-01", tax_system: "general", cost_method });
	return org;
}

// a valid EDRPOU code (8 digits with the check digit) from a 7-digit seed
function edrpou(seed) {
	const base = String(seed).padStart(7, "0");
	const w = seed >= 3000000 && seed < 6000000 ? [7, 1, 2, 3, 4, 5, 6] : [1, 2, 3, 4, 5, 6, 7];
	let check = [...base].reduce((s, d, i) => s + +d * w[i], 0) % 11;
	if (check === 10) check = [...base].reduce((s, d, i) => s + +d * (w[i] + 2), 0) % 11;
	return base + (check < 10 ? check : 0);
}

// rows of a register written by a document (registrar), sorted by line
async function moves(api, register, registrar, fields = ["*"]) {
	return api.list(register, { filters: { registrar }, fields, order_by: "line_no asc" });
}

// balance of a register resource by filters: the plain sum (an expense is written negative, docs/05-платформа.md, T-2264)
async function balance(api, register, filters, resource = "qty") {
	const rows = await api.list(register, { filters, fields: [resource] });
	return round3(rows.reduce((s, x) => s + (Number(x[resource]) || 0), 0));
}

// the site date of today (YYYY-MM-DD, Kyiv)
function today() {
	return new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Kyiv" });
}

function round2(v) {
	return Math.round((v + Number.EPSILON) * 100) / 100;
}

function round3(v) {
	return Math.round((v + Number.EPSILON) * 1000) / 1000;
}

Object.assign(module.exports, {
	make_supplier, make_warehouse, goods_row, post_purchase_receipt, post_sales_shipment, make_organization, moves, balance, today, round2,
});

// ---------------------------------------------------------------- sections 1, 2 (company, counterparties)

// a valid RNOKPP (10 digits with the check digit) from a 9-digit seed
function rnokpp(seed) {
	const base = String(seed).padStart(9, "0").slice(0, 9);
	const w = [-1, 5, 7, 9, 4, 6, 10, 5, 7];
	const check = ([...base].reduce((s, d, i) => s + +d * w[i], 0) % 11 + 11) % 11 % 10;
	return base + check;
}

Object.assign(module.exports, { edrpou, rnokpp });

// an organization of a test with no documents is removed with what its creation made (cash box, policy records, responsible persons); `admin` — Administrator
async function drop_organization(admin, name) {
	for (const doctype of ["Cash Box", "Responsible Person", "Accounting Policy"]) {
		for (const row of await admin.list(doctype, { filters: { organization: name }, fields: ["name"] })) await admin.delete(doctype, row.name);
	}
	await admin.delete("Organization", name);
}

Object.assign(module.exports, { drop_organization });
