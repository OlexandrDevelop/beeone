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
