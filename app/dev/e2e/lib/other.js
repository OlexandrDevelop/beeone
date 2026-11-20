// Helpers of the section 14 «Інші підсистеми» scenarios (scenarios/other.spec.js): retail, CRM, manufacturing, works, budgeting.
// Data goes through the API; the functional option a scenario needs is switched on by Administrator and put back at the end.
const { refs, make_item, make_contract } = require("./data");
const { set_settings } = require("./sales");

// runs `body` with the functional options on (HiveFirm Settings), puts the old values back afterwards
async function with_options(admin, options, body) {
	const old = await set_settings(admin, options);
	try {
		return await body();
	} finally {
		// a scenario that stopped with an open retail shift cannot switch the option off: the failure of the test is the report, not this
		await set_settings(admin, old).catch((e) => console.warn(`опції не повернуто: ${e.message.slice(0, 200)}`));
	}
}

// the VAT rate 0 % «Без ПДВ» of the test site (the organization of the test is not a VAT payer: a retail row without VAT has it)
async function vat_zero(admin) {
	const found = await admin.exists("VAT Rate", { rate: 0 });
	if (found) return found;
	return (await admin.insert({ doctype: "VAT Rate", vat_code: "e2e0", vat_name: "Без ПДВ E2E", vat_kind: "not_object", rate: 0 })).name;
}

// a retail point of the test: emulator of the fiscal device (no real fiscalization), an automated store with its price type,
// a register of the test user (cashier with the right to close the shift)
async function make_retail(admin, tag, cashier) {
	const r = await refs(admin);
	const settings = await admin.get_doc("HiveFirm Settings", "HiveFirm Settings");
	const device = await admin.insert({
		doctype: "Fiscal Device Setting", title: `ФП ${tag}`, organization: r.organization, provider: "emulator", fiscal_number: "1" + String(Math.floor(Math.random() * 1e8)).padStart(8, "0"),
	});
	const price_type = await admin.insert({ doctype: "Price Type", title: `Роздр ${tag}`, for_sale: 1, amount_includes_vat: 1, currency: "UAH" });
	const store = await admin.insert({ doctype: "Business Unit", title: `Магазин ${tag}`, unit_type: "retail_store", retail_point_kind: "automated", retail_price_type: price_type.name });
	const customer = (await admin.list("Counterparty", { filters: { predefined_id: "retail_customer" } }))[0].name;
	const contract = await make_contract(admin, customer, r.organization, {});
	const register = await admin.insert({
		doctype: "POS Register", title: `Каса ${tag}`, organization: r.organization, store: store.name, warehouse: store.name, fiscal_device: device.name, cash_box: r.cash_box, currency: "UAH",
		price_type: price_type.name, retail_customer: customer, retail_contract: contract.name, business_line: settings.default_business_line, allow_negative_stock: 1, cashiers: [{ user: cashier, can_close_shift: 1 }],
	});
	return { r, device, price_type, store, customer, contract, register, vat0: await vat_zero(admin) };
}

// a posted Customer Order of an existing counterparty (one row, VAT 20 % on top): { order, contract, item }
async function make_order_for(api, tag, counterparty, { qty = 2, price = 100 } = {}) {
	const r = await refs(api);
	const contract = await make_contract(api, counterparty, r.organization);
	const item = await make_item(api, tag);
	const rate = (await api.get_doc("VAT Rate", r.vat_rate)).rate;
	const amount = qty * price;
	const vat = Math.round(amount * rate) / 100;
	const order = await api.submit({
		doctype: "Customer Order", counterparty, contract: contract.name, organization: r.organization, department: r.department, order_state: r.customer_order_state, currency: "UAH",
		exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable",
		inventory: [{ item: item.name, qty, uom_doctype: "UOM", uom: r.uom, price, amount, vat_rate: r.vat_rate, vat_amount: vat, total: amount + vat }],
	});
	return { order, contract, item };
}

// the stages of the sales funnel docs/crm/етапи-воронки.md names as predefined (found by title, made when the site has none)
async function ensure_stages(admin) {
	const defs = [["Новий", "open", 1, 10], ["Кваліфікація", "open", 2, 30], ["Пропозиція", "open", 3, 60], ["Виграно", "won", 90, 100], ["Втрачено", "lost", 99, 0]];
	for (const [title, stage_kind, sort_order, probability] of defs) await admin.ensure({ title }, { doctype: "Lead Stage", title, stage_kind, sort_order, probability });
	return Object.fromEntries(defs.map(([title]) => [title, title]));
}

module.exports = { make_order_for, ensure_stages, with_options, vat_zero, make_retail, make_item };
