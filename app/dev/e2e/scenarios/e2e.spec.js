// Розділ 16 «Наскрізні бізнес-процеси» docs/тестування/сценарії-e2e.md (E2E-01…E2E-04).
// Очікування — з docs/продажі, docs/закупівлі, docs/гроші, docs/взаєморозрахунки, docs/пдв, docs/фінанси, docs/компанія.
// Документи-передумови — через API з унікальним tag; ключові дії (проведення, звіти) користувач робить у браузері.
// Кожен сценарій веде свій ланцюг на власних контрагентах і товарах, тож звіти за ними точні на спільному сайті.
const { test, expect } = require("../lib/fixtures");
const { refs, make_counterparty, make_contract, make_item, make_organization, make_warehouse, goods_row, today, round2 } = require("../lib/data");
const S = require("../lib/sales");
const M = require("../lib/money");

const settings = (api) => api.get_doc("BeeOne Settings", "BeeOne Settings");

// an organization of the test — a payer of VAT (a tax invoice is written only by a payer, docs/пдв/податкова-накладна.md)
async function make_org(admin, tag, cost_method = "average_month") {
	const org = await make_organization(admin, tag, cost_method);
	await admin.update("Organization", org.name, { vat_number: String(100000000000 + Math.floor(Math.random() * 899999999999)) });
	for (const p of await admin.list("Accounting Policy", { filters: { organization: org.name } })) await admin.update("Accounting Policy", p.name, { vat_payer: 1, vat_return_periodicity: "month" });
	return org;
}

// the world of a trade scenario: its own organization, its bank account, a supplier, a customer (a payer of VAT with an ІПН) and an item
async function make_trade(api, admin, tag, { stock = 0, cost = 40 } = {}) {
	const org = await make_org(admin, tag);
	const bank_account = (await M.make_bank_account(admin, tag, { owner: org.name })).name;
	const m = { ...(await M.money_refs(api)), organization: org.name, bank_account };
	const r = { ...(await refs(api)), organization: org.name };
	const itn = String(100000000000 + Math.floor(Math.random() * 899999999999));
	const counterparty = await make_counterparty(api, tag, { itn });
	const contract = await make_contract(api, counterparty.name, org.name);
	const item = await make_item(api, tag);
	const rate = (await api.get_doc("VAT Rate", r.vat_rate)).rate;
	const business_line = (await settings(api)).default_business_line;
	const sale = { r, counterparty, contract, item, rate, business_line };
	const sup = await make_counterparty(api, `${tag}-П`, { counterparty_name: `Постачальник ${tag}`, is_customer: 0, is_supplier: 1 });
	const supplier = { counterparty: sup, contract: await make_contract(api, sup.name, org.name, { contract_kind: "with_supplier" }) };
	if (stock) await S.make_stock(api, sale, stock, cost);
	return { org, m, r, sale, supplier };
}

// a posted Supplier Order of the supplier: rows [{ item, qty, price }]
async function post_supplier_order(api, supplier, rows, values = {}, unit) {
	const r = { ...(await refs(api)), ...(unit ? { uom: unit } : {}) };
	return api.submit({
		doctype: "Supplier Order", organization: r.organization, counterparty: supplier.counterparty.name, contract: supplier.contract.name, currency: "UAH",
		exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable", order_state: (await settings(api)).new_supplier_order_state, receipt_warehouse: r.warehouse,
		department: r.department, receipt_date: today(), inventory: rows.map((x) => goods_row(r, x.item, x.qty, x.price)), ...values,
	});
}

// the draft document is opened in the browser and posted with «Провести»; returns the saved document
async function post_in_browser(desk, api, doctype, name) {
	await desk.open_form(doctype, name);
	const res = await S.try_post(desk);
	expect(res, `«Провести» ${doctype} ${name}: ${res.messages.join(" | ")}`).toMatchObject({ posted: true });
	await desk.close_all();
	return api.get_doc(doctype, name);
}

// the row of an item in a report (a total row has no item)

const item_row = (rows, item) => rows.find((x) => x.item === item || x.drill_item === item);

// a posted Purchase Receipt of the supplier in the unit of the item (rows [{ item, qty, price }] — item as a document); `values` override the header
async function receive(api, tag, trade, rows, values = {}) {
	const { r, supplier, sale } = trade;
	const unit = { ...r, uom: sale.item.stock_uom };
	return api.submit({
		doctype: "Purchase Receipt", operation_kind: "from_supplier", organization: r.organization, counterparty: supplier.counterparty.name, contract: supplier.contract.name,
		supplier_number: `ПН-${tag}`, supplier_date: today(), warehouse: r.warehouse, department: r.department, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1,
		vat_taxation: "taxable", inventory: rows.map((x) => goods_row(unit, x.item, x.qty, x.price)), ...values,
	});
}

// the DocType has the field (docs of the subsystem name it, the metadata are the facts)
const has_field = async (api, doctype, field) =>
	(await api.get_doc("DocType", doctype)).fields.some((f) => f.fieldname === field);

// a posted Tax Invoice of the first event — «За відвантаженням» of a sales shipment or «За оплатою» of a bank receipt (prepayment):
// filled by the handler of the form (base_document → header and rows, А1)
async function fill_tax_invoice(api, base, base_document_type = "Sales Shipment", contract, manual_code) {
	const operation_kind = base_document_type === "Sales Shipment" ? "shipment" : "prepayment";
	const stub = { doctype: "Tax Invoice", organization: base.organization, operation_kind, tax_invoice_kind: "ordinary", base_document_type, base_document: base.name, posting_date: today() };
	let res = await api.call("beeone_app.core.api.field_changed", { doc: stub, fieldname: "base_document", confirmed: [] });
	if (res && (res.need_confirmation || res.confirmation)) res = await api.call("beeone_app.core.api.field_changed", { doc: stub, fieldname: "base_document", confirmed: [(res.confirmation || res).key || "confirm"] });
	// the item of a row gives its description and УКТЗЕД code («Номенклатура › При зміні» of the row)
	for (const [i, row] of (res.doc.items || []).entries()) {
		const filled = await api.call("beeone_app.core.api.field_changed", { doc: res.doc, fieldname: "items.item", row_name: row.name || i, confirmed: [] }).catch(() => null);
		if (filled && filled.doc) res.doc = filled.doc;
	}
	// a row of a payment has no item: its description is typed; a goods row without the code of the item gets the code typed
	// (BUG E2E-02-1: the item has no field «Код УКТЗЕД» — see the test E2E-02)
	for (const row of res.doc.items || []) {
		if (!row.item_description) row.item_description = "Попередня оплата за товари";
		if (row.item && !row.uktzed_code) row.uktzed_code = "2201";
		if (!row.item && manual_code) row.uktzed_code = manual_code;
	}
	// a payment has the contract in its rows, not in the header: the form takes it from the row of the payment
	if (!res.doc.contract) res.doc.contract = contract;
	return res.doc;
}

const post_tax_invoice = async (api, base, base_document_type, contract, manual_code) => api.submit(await fill_tax_invoice(api, base, base_document_type, contract, manual_code));

// a posted Tax Invoice «Зареєстровано в ЄРПН»: the status comes only from the receipt of the ERPN exchange, not from an edit,
// so the test site gets it saved with the status and posted by the server method (as dev/e2e/lib/vat.js make_tax_invoice)
async function post_registered_tax_invoice(api, base) {
	const doc = await fill_tax_invoice(api, base);
	Object.assign(doc, { erpn_status: "registered", erpn_reg_number: `${Date.now() % 1e9}`, erpn_reg_date: `${today()} 10:00:00` });
	const saved = await api.insert(doc);
	await api.call("run_doc_method", { method: "submit", dt: "Tax Invoice", dn: saved.name });
	return api.get_doc("Tax Invoice", saved.name);
}

// a prepayment tax invoice: its rows have no item, so no УКТЗЕД code is due (docs/пдв/податкова-накладна.md:336);
// returns { invoice, refused } — `refused` is the server message when the code was demanded all the same (the invoice is then posted with a typed code)
async function post_prepayment_invoice(api, payment, contract) {
	try {
		return { invoice: await post_tax_invoice(api, payment, "Bank Receipt", contract), refused: null };
	} catch (e) {
		if (!/uktzed_code/.test(e.message)) throw e;
		return { invoice: await post_tax_invoice(api, payment, "Bank Receipt", contract, "2201"), refused: e.message };
	}
}

const vat_liability = async (api, counterparty) =>
	round2((await api.list("VAT Liabilities", { filters: { counterparty }, fields: ["vat_amount"] })).reduce((s, x) => s + (x.vat_amount || 0), 0));

test("E2E-01 Торговий цикл: замовлення постачальнику → прибуткова → замовлення покупця → рахунок → оплата → видаткова → ПН → звіти", async ({ page, desk, api, admin, tag }) => {
	const { m, r, sale, supplier } = await make_trade(api, admin, tag);
	const org = { organization: r.organization };
	const { from, to } = S.month_period();
	const item = sale.item.name;
	await desk.open();

	await test.step("замовлення постачальнику 10 × 50 → прибуткова накладна: залишок 10, борг постачальнику 600", async () => {
		const order = await post_supplier_order(api, supplier, [{ item, qty: 10, price: 50 }], org, sale.item.stock_uom);
		expect(await S.balance(api, "Supplier Orders Register", { ...org, supplier_order: order.name }), "замовлено").toBe(10);
		const receipt = await receive(api, tag, { r, supplier, sale }, [{ item, qty: 10, price: 50 }], { supplier_order: order.name });
		expect((await S.stock(api, sale)).total, "залишок складу після оприбуткування").toBe(10);
		expect(await M.supplier_balance(api, supplier.counterparty.name, "debt"), "борг постачальнику 500 + ПДВ 100").toBe(600);
		expect(receipt.docstatus).toBe(1);
	});

	let order, shipment, payment;
	await test.step("замовлення покупця 6 × 100 з резервом → рахунок на оплату → оплата 720 від покупця (аванс)", async () => {
		order = await S.make_order(api, sale, [{ qty: 6, price: 100, reserve: 6 }]);
		expect(await S.balance(api, "Customer Orders Register", { customer_order: order.name }), "замовлено покупцем").toBe(6);
		const invoice = await api.call("beeone_app.sales.doctype.customer_order.customer_order_basis.make_sales_invoice", { source_name: order.name });
		invoice.bank_account = invoice.bank_account || m.bank_account;
		invoice.due_date = invoice.due_date || today();
		const saved = await api.submit(invoice);
		expect(saved.document_amount, "рахунок на оплату: 600 + ПДВ 120").toBe(720);
		payment = await M.post_bank_receipt(api, m, m.bank_account, sale.counterparty, [{ contract: sale.contract.name, amount: 720, extra: { settlement_type: "advance", order_type: "Customer Order", order: order.name } }]);
		expect(await M.customer_balance(api, sale.counterparty.name, "advance"), "аванс покупця").toBe(720);
	});

	await test.step("оплата — перша подія: податкова накладна за оплатою (аванс), зобов'язання ПДВ 120", async () => {
		// docs/пдв/податкова-накладна.md: оплата раніше відвантаження — перша подія, ПН «За оплатою»: база 600, ПДВ 120
		const { invoice, refused } = await post_prepayment_invoice(api, payment, sale.contract.name);
		// BUG E2E-01-1: ПН за оплатою (рядок без номенклатури) не записується без коду УКТЗЕД — docs/тестування/дефекти/E2E-01-1.md
		expect.soft(refused, "BUG E2E-01-1: рядок ПН за оплатою не потребує коду УКТЗЕД (docs/пдв/податкова-накладна.md:336)").toBeNull();
		expect([invoice.total_base, invoice.total_vat], "ПН за оплатою: база і ПДВ").toEqual([600, 120]);
		expect(await vat_liability(api, sale.counterparty.name), "регістр «ПДВ: податкові зобов'язання»").toBe(120);
	});

	await test.step("видаткова накладна на підставі замовлення проводиться у формі: залишок 4, аванс зараховано, борг 0", async () => {
		const draft = await api.call("beeone_app.sales.doctype.customer_order.customer_order_basis.make_sales_shipment", { source_name: order.name });
		draft.business_line = draft.business_line || sale.business_line;
		draft.warehouse = draft.warehouse || r.warehouse;
		const saved = await api.insert(draft);
		shipment = await post_in_browser(desk, api, "Sales Shipment", saved.name);
		// А7: собівартість списання — попередня середня на момент проведення (6 × 50) у регістрі «Запаси» (docs/продажі/видаткова-накладна.md:139)
		expect(await S.balance(api, "Stock", { registrar: shipment.name }, "amount"), "собівартість списання").toBe(-300);
		expect((await S.stock(api, sale)).total, "залишок складу після відвантаження").toBe(4);
		expect(await M.customer_balance(api, sale.counterparty.name, "advance"), "аванс зараховано").toBe(0);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt"), "борг покупця 720 − 720").toBe(0);
	});

	await test.step("ПН за відвантаженням не потрібна: оплата 720 покрила відвантаження, зобов'язання ПДВ лишилось 120", async () => {
		// BUG E2E-01-2: оплата пише в регістр першої події базу з ПДВ (720), а ПН за оплатою списує базу без ПДВ (600): залишок 120
		// «невиписаної бази» дає ще одну ПН за відвантаженням на 480 + 96 — docs/тестування/дефекти/E2E-01-2.md
		const rest = await api.list("VAT First Event", { filters: { counterparty: sale.counterparty.name }, fields: ["base", "vat_amount"] });
		expect.soft([round2(rest.reduce((x, y) => x + y.base, 0)), round2(rest.reduce((x, y) => x + y.vat_amount, 0))], "BUG E2E-01-2: залишок регістра першої події після ПН за оплатою (docs/пдв/регістр-перша-подія.md:34)").toEqual([0, 0]);
		expect.soft((await fill_tax_invoice(api, shipment)).items, "BUG E2E-01-2: рядків для ПН за відвантаженням немає (А1: аванс у межах відвантаження)").toEqual([]);
		expect(await vat_liability(api, sale.counterparty.name)).toBe(120);
	});

	await test.step("звіт «Залишки запасів»: початок 0, прихід 10, видаток 6, кінець 4", async () => {
		const rows = await S.report(desk, "Stock Balance Report", { date_from: from, date_to: to, item: [item], warehouse: [r.warehouse] });
		const row = rows.find((x) => x.drill_item === item && x.indent === 1);
		expect(row && [row.opening_qty, row.closing_qty], "залишки").toEqual([0, 4]);
	});
	await test.step("звіти розрахунків: борг покупця 0 і аванс 0, борг постачальнику 600", async () => {
		const period = { period_from: M.days_ago(30), period_to: today(), organization: r.organization };
		const own = (await S.report(desk, "Customer Settlements Report", { ...period, counterparty: sale.counterparty.name })).find((x) => x.counterparty === sale.counterparty.name);
		// BUG VZR-01-1: звіт «Розрахунки з покупцями» не формує рядків — docs/тестування/дефекти/VZR-01-1.md
		expect.soft(own, "BUG VZR-01-1: рядок покупця у звіті «Розрахунки з покупцями»").toBeTruthy();
		if (own) expect([own.debt_closing, own.advance_closing], "борг і аванс покупця на кінець").toEqual([0, 0]);
		const sup = (await S.report(desk, "Supplier Settlements Report", { ...period, counterparty: supplier.counterparty.name })).find((x) => x.counterparty === supplier.counterparty.name);
		// BUG E2E-01-3: звіт «Розрахунки з постачальниками» не формує рядків — docs/тестування/дефекти/E2E-01-3.md
		expect.soft(sup, "BUG E2E-01-3: рядок постачальника у звіті «Розрахунки з постачальниками» (docs/взаєморозрахунки/звіт-розрахунки-з-постачальниками.md:66)").toBeTruthy();
		if (sup) expect(sup.debt_closing, "борг постачальнику на кінець").toBe(600);
	});
	await test.step("звіт «Валовий прибуток»: виручка 600; собівартість до закриття місяця 0 (docs/продажі/регістр-продажі.md:44)", async () => {
		const rows = await S.report(desk, "Gross Profit Report", { date_from: from, date_to: to, item });
		const row = rows.find((x) => x.item === item);
		expect(row && [row.qty, row.revenue, row.cost], "кількість, виручка без ПДВ, собівартість відкритого місяця").toEqual([6, 600, 0]);
	});
	await test.step("реєстр ПН: ПН покупця з ПДВ 120", async () => {
		const rows = await S.report(desk, "Tax Invoice Register", { organization: r.organization, date_from: from, date_to: to, direction: "issued", counterparty: sale.counterparty.name });
		const row = rows.find((x) => x.counterparty === sale.counterparty.name);
		// BUG E2E-01-4: звіт «Реєстр ПН» не формує рядків — docs/тестування/дефекти/E2E-01-4.md
		expect.soft(row, "BUG E2E-01-4: рядок ПН у звіті «Реєстр ПН» (docs/пдв/звіт-реєстр-пн.md)").toBeTruthy();
		if (row) expect(row.vat_amount, "ПДВ у реєстрі ПН").toBe(120);
	});
	await test.step("декларація з ПДВ за місяць: зобов'язання 120 (рядок 6.1 і 10.1)", async () => {
		const month = Number(today().slice(5, 7));
		const rows = await S.report(desk, "VAT Return", { organization: r.organization, periodicity: "month", year: Number(today().slice(0, 4)), period_number: month, report_type: "original", include_unregistered: 1 });
		const line = (code) => rows.find((x) => x.line === code);
		expect([line("6.1")?.vat_amount, line("10.1")?.vat_amount], "ПДВ за ставкою 20 % і всього зобов'язань").toEqual([120, 120]);
	});
});

test("E2E-02 Повернення: продаж → повернення від покупця → повернення коштів → коригування ПН", async ({ page, desk, api, admin, tag }) => {
	const { m, r, sale } = await make_trade(api, admin, tag, { stock: 10 });
	const { from, to } = S.month_period();
	const item = sale.item.name;
	await desk.open();

	// BUG E2E-02-1: картка номенклатури не має поля «Код УКТЗЕД» (customs_code): рядок ПН за відвантаженням не бере код з картки — docs/тестування/дефекти/E2E-02-1.md
	expect.soft(await has_field(api, "Item", "customs_code"), "BUG E2E-02-1: поле «Код УКТЗЕД» у номенклатурі (docs/номенклатура/номенклатура.md:46)").toBe(true);
	let shipment, invoice, ret;
	await test.step("продаж 5 × 100 з оплатою 600 і ПН: борг 0, ПДВ 100", async () => {
		shipment = await S.make_shipment(api, sale, [{ qty: 5, price: 100 }], { post: true });
		// ПН за відвантаженням — до оплати: оплата вже виписаного відвантаження — не аванс і нової ПН не вимагає;
		// ПН зареєстрована в ЄРПН: коригувати можна лише зареєстровану (docs/пдв/розрахунок-коригування.md:257)
		invoice = await post_registered_tax_invoice(api, shipment);
		await M.post_bank_receipt(api, m, m.bank_account, sale.counterparty, [{ contract: sale.contract.name, amount: 600 }]);
		expect((await S.stock(api, sale)).total).toBe(5);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt")).toBe(0);
		expect(await vat_liability(api, sale.counterparty.name)).toBe(100);
	});
	await test.step("повернення від покупця 2 шт на підставі накладної проводиться у формі: склад 7, продано 3", async () => {
		const draft = await api.call("beeone_app.sales.doctype.sales_shipment.sales_shipment_basis_out.make_customer_return", { source_name: shipment.name });
		Object.assign(draft.inventory[0], S.line(sale, 2, 100, { row_order: draft.inventory[0].row_order }));
		draft.business_line = draft.business_line || sale.business_line;
		const saved = await api.insert(draft);
		ret = await post_in_browser(desk, api, "Customer Return", saved.name);
		expect((await S.stock(api, sale)).total, "повернено на склад").toBe(7);
		expect(await S.balance(api, "Sales Register", { item }), "продано мінус повернено").toBe(3);
		expect(await M.customer_balance(api, sale.counterparty.name, "advance"), "повернення 240 — переплата покупця").toBe(240);
	});
	await test.step("повернення коштів покупцю 240: переплата 0, залишок на рахунку зменшено", async () => {
		const before = await M.cash_balance(api, m.bank_account, "bank");
		await api.submit({
			doctype: "Bank Payment", posting_date: today(), organization: r.organization, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, operation_kind: "customer_refund",
			bank_account: m.bank_account, counterparty: sale.counterparty.name, cash_flow_item: m.cfi_payment, document_amount: 240, payment_purpose: "Повернення коштів за товар",
			payment_details: [M.payment_row(m, sale.contract.name, 240, { settlement_type: "advance" })],
		});
		expect(await M.customer_balance(api, sale.counterparty.name, "advance"), "переплата повернена").toBe(0);
		expect(await M.cash_balance(api, m.bank_account, "bank"), "залишок на рахунку").toBe(round2(before - 240));
	});
	await test.step("коригування ПН (розрахунок коригування): ПДВ зобов'язання 100 → 60", async () => {
		const row = invoice.items[0];
		const adjustment = await api.submit({
			doctype: "Tax Invoice Adjustment", operation_kind: "decrease", organization: r.organization, counterparty: sale.counterparty.name, contract: sale.contract.name,
			tax_invoice: invoice.name, adjustment_date: today(), adjustment_reason: "return", base_document_type: "Customer Return", base_document: ret.name, currency: "UAH",
			items: [{ invoice_row: 1, item_description: row.item_description, qty_before: 5, qty_after: 3, price_before: 100, price_after: 100, vat_rate: row.vat_rate, delta_base: -200, delta_vat: -40 }],
		});
		// E2E-02-2 (виправлено): відмову для незареєстрованої ПН перевіряє PDV-04; тут ПН зареєстрована
		expect(invoice.erpn_status, "ПН-підстава зареєстрована в ЄРПН").toBe("registered");
		expect([adjustment.delta_base, adjustment.delta_vat]).toEqual([-200, -40]);
		expect(await vat_liability(api, sale.counterparty.name), "ПДВ після коригування").toBe(60);
	});
	await test.step("звіти: залишок 7, борг 0, продано 3 шт", async () => {
		const stock = (await S.report(desk, "Stock Balance Report", { date_from: from, date_to: to, item: [item], warehouse: [r.warehouse] })).find((x) => x.drill_item === item && x.indent === 1);
		expect(stock && stock.closing_qty, "залишок").toBe(7);
		const own = (await S.report(desk, "Customer Settlements Report", { period_from: M.days_ago(30), period_to: today(), organization: r.organization, counterparty: sale.counterparty.name })).find((x) => x.counterparty === sale.counterparty.name);
		// BUG VZR-01-1: звіт «Розрахунки з покупцями» не формує рядків — docs/тестування/дефекти/VZR-01-1.md
		expect.soft(own, "BUG VZR-01-1: рядок покупця у звіті «Розрахунки з покупцями»").toBeTruthy();
		if (own) expect([own.debt_closing, own.advance_closing], "борг і аванс покупця").toEqual([0, 0]);
		const gp = (await S.report(desk, "Gross Profit Report", { date_from: from, date_to: to, item })).find((x) => x.item === item);
		expect(gp && [gp.qty, gp.revenue], "продано 5 − повернено 2: кількість 3, виручка 300").toEqual([3, 300]);
		// повернення пише собівартість від'ємною (docs/продажі/регістр-продажі.md:46): 2 × 40
		expect(await S.balance(api, "Sales Register", { registrar: ret.name }, "cost"), "собівартість повернення").toBe(-80);
		const reg = (await S.report(desk, "Tax Invoice Register", { organization: r.organization, date_from: from, date_to: to, direction: "issued", counterparty: sale.counterparty.name })).find((x) => x.counterparty === sale.counterparty.name);
		expect.soft(reg, "BUG E2E-01-4: ПН у звіті «Реєстр ПН»").toBeTruthy();
	});
});

test("E2E-03 Місяць роботи: серія документів → закриття місяця → прибутки і збитки, баланс", async ({ page, desk, api, admin, tag }) => {
	// окремий місяць і окрема організація: закриття не блокує інші сценарії (docs/фінанси/закриття-місяця.md: один документ на організацію й місяць)
	const MONTH = "2026-10";
	const day = (d) => `${MONTH}-${String(d).padStart(2, "0")}`;
	const { m, r, sale, supplier } = await make_trade(api, admin, tag);
	const org = { organization: r.organization };
	const item = sale.item.name;
	let shipment;

	await test.step("серія документів жовтня: прибуткова 10 × 50, продаж 6 × 100, оплата 300 від покупця, витрати 50", async () => {
		await receive(api, tag, { r, supplier, sale }, [{ item, qty: 10, price: 50 }], { posting_date: day(5), supplier_date: day(5) });
		shipment = await S.make_shipment(api, sale, [{ qty: 6, price: 100 }], { post: true, values: { posting_date: day(10) } });
		await M.post_bank_receipt(api, m, m.bank_account, sale.counterparty, [{ contract: sale.contract.name, amount: 300 }], { posting_date: day(12) });
		await api.submit({
			doctype: "Bank Payment", posting_date: day(15), organization: r.organization, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, operation_kind: "other",
			bank_account: m.bank_account, cash_flow_item: m.cfi_payment, income_expense_item: m.other_expenses, business_line: sale.business_line, document_amount: 50,
			payment_purpose: "Банківські послуги",
		});
		expect((await S.stock(api, sale)).total, "залишок на кінець місяця").toBe(4);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt"), "борг покупця 720 − 300").toBe(420);
		expect(await M.supplier_balance(api, supplier.counterparty.name, "debt"), "борг постачальнику").toBe(600);
	});

	await test.step("до закриття: собівартість продажу в регістрі «Продажі» ще 0", async () => {
		expect(await S.balance(api, "Sales Register", { registrar: shipment.name }, "cost")).toBe(0);
	});

	await test.step("закриття місяця: документ проводиться, кроки виконано, собівартість 300 записано", async () => {
		const closing = await api.submit({ doctype: "Month Closing", organization: r.organization, period_month: `${MONTH}-01`, lock_after: 1, comment: tag });
		const done = await api.get_doc("Month Closing", closing.name);
		expect(done.docstatus).toBe(1);
		expect(await S.balance(api, "Sales Register", { sales_document: shipment.name }, "cost"), "собівартість реалізації після закриття (6 × 50)").toBe(300);
	});

	await desk.open();
	const period = { period_from: day(1), period_to: day(31), organization: r.organization };
	await test.step("звіт «Валовий прибуток» за жовтень: виручка 600, собівартість 300, прибуток 300", async () => {
		const row = (await S.report(desk, "Gross Profit Report", { date_from: day(1), date_to: day(31), item })).find((x) => x.item === item);
		expect(row && [row.revenue, row.cost, row.gross_profit]).toEqual([600, 300, 300]);
	});
	await test.step("звіт «Прибутки і збитки»: доходи 600, собівартість 300, валовий прибуток 300, витрати 50, чистий результат 250", async () => {
		const rows = await S.report(desk, "Profit And Loss", { ...period, source: "Доходи і витрати", periodicity: "none" });
		const total = rows.slice(rows.findIndex((x) => x.row_label === "Усього"));
		const by = (group) => total.find((x) => x.is_group_row && x.result_group === group)?.amount;
		expect([by("income"), by("cost_of_goods"), by("direct_expense")], "доходи, собівартість реалізації, витрати").toEqual([600, 300, 50]);
		expect(total.find((x) => x.row_label === "Валовий прибуток")?.gross_profit, "валовий прибуток = звіт «Валовий прибуток»").toBe(300);
		expect(total.find((x) => x.row_label === "Чистий фінансовий результат")?.net_result, "Σ доходів − Σ витрат").toBe(250);
		// закритий місяць: джерело «Фінансовий результат» збігається (docs/фінанси/звіт-прибутки-і-збитки.md, «Перевірка правильності»)
		const closed = await S.report(desk, "Profit And Loss", { ...period, source: "Фінансовий результат", periodicity: "none" });
		expect(closed.find((x) => x.row_label === "Чистий фінансовий результат")?.net_result, "фінансовий результат закритого місяця").toBe(250);
		expect(await S.balance(api, "Financial Result", { organization: r.organization }, "result"), "регістр «Фінансовий результат»").toBe(250);
	});
	await test.step("звіт «Залишки запасів» на 31.10: 4 шт", async () => {
		const row = (await S.report(desk, "Stock Balance Report", { date_from: day(1), date_to: day(31), item: [item], warehouse: [r.warehouse] })).find((x) => x.drill_item === item && x.indent === 1);
		expect(row && [row.opening_qty, row.closing_qty]).toEqual([0, 4]);
	});
	await test.step("баланс на 31.10: запаси 200, гроші 250, борг покупця 420, борг постачальнику 600 (за регістрами, docs/фінанси/звіт-баланс.md «Перевірка правильності»)", async () => {
		const rows = await S.report(desk, "Management Balance Sheet", { as_of_date: day(31), organization: r.organization, amount_in: "Валюта обліку", expand_by: "Рахунки", include_current_result: 1 });
		const bal = (account) => rows.find((x) => x.account === account)?.balance ?? 0;
		// регістри — факт: запаси 500 − 300, гроші 300 − 50, розрахунки
		expect(await S.balance(api, "Stock", { organization: r.organization }, "amount"), "регістр «Запаси»").toBe(200);
		expect(await M.cash_balance(api, m.bank_account, "bank"), "регістр «Грошові кошти»").toBe(250);
		// BUG E2E-03-1: прибуткова, видаткова й оплата покупця не пишуть управлінських проводок — баланс не збігається з регістрами
		// (docs/фінанси/регістр-управлінський.md:204) — docs/тестування/дефекти/E2E-03-1.md
		expect.soft([bal("20.1"), bal("10.2"), bal("30.1"), bal("31.1")], "BUG E2E-03-1: рахунки балансу 20.1, 10.2, 30.1, 31.1 за регістрами").toEqual([200, 250, 420, 600]);
		const check = rows.find((x) => x.control);
		expect(check && (check.balance || 0), "Актив − Пасив").toBe(0);
	});
});

test("E2E-04 Новий користувач з нуля: організація, склад, каса, довідники → перший продаж", async ({ page, desk, api, admin, tag }) => {
	// окрема нова організація з власними складом, підрозділом і касою: до першого продажу в ній немає жодного документа
	const { org, m: base, r, sale, supplier } = await make_trade(api, admin, tag);
	const warehouse = await make_warehouse(admin, tag);
	const department = await admin.insert({ doctype: "Business Unit", title: `Підрозділ ${tag}`, unit_type: "department" });
	const cash_box = await M.make_cash_box(admin, tag, { organization: org.name });
	Object.assign(r, { warehouse: warehouse.name, department: department.name });
	const m = { ...base, organization: org.name };
	const item = sale.item.name;
	const own = { organization: org.name, warehouse: warehouse.name, department: department.name };
	await desk.open();

	await test.step("довідники нової організації створені й видимі в списках", async () => {
		expect((await api.get_doc("Organization", org.name)).title).toBe(`ТОВ ${tag}`);
		for (const [doctype, title] of [["Cash Box", cash_box.title], ["Business Unit", warehouse.title]]) {
			await desk.open_list(doctype);
			// the list shows one page of a long catalog (cash boxes sort by organization): the record is found by the filter on its name
			await page.evaluate((t) => void cur_list.filter_area.add([[cur_list.doctype, "title", "=", t]]), title);
			await desk.idle();
			await expect(desk.active().getByText(title).first(), `«${title}» у списку ${doctype}`).toBeVisible();
		}
		await desk.close_all();
		expect(await api.exists("Accounting Policy", { organization: org.name }), "облікова політика організації").toBeTruthy();
	});
	await test.step("перше оприбуткування від постачальника: 10 × 50 на новий склад", async () => {
		await receive(api, tag, { r, supplier, sale }, [{ item, qty: 10, price: 50 }]);
		expect((await S.stock(api, sale)).total).toBe(10);
	});
	let shipment;
	await test.step("перший продаж 4 × 100 проводиться у формі: залишок 6, борг покупця 480", async () => {
		const draft = await S.make_shipment(api, sale, [{ qty: 4, price: 100 }]);
		shipment = await post_in_browser(desk, api, "Sales Shipment", draft.name);
		expect([shipment.warehouse, shipment.organization], "склад і організація документа").toEqual([warehouse.name, org.name]);
		expect((await S.stock(api, sale)).total, "залишок нового складу").toBe(6);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt"), "борг покупця 400 + ПДВ 80").toBe(480);
	});
	await test.step("оплата готівкою 480 до нової каси: борг 0, залишок каси 480", async () => {
		await M.post_cash_receipt(api, m, cash_box.name, sale.counterparty, [{ contract: sale.contract.name, amount: 480 }]);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt")).toBe(0);
		expect(await M.cash_balance(api, cash_box.name, "cash"), "регістр «Грошові кошти»").toBe(480);
	});
	const { from, to } = S.month_period();
	await test.step("звіти: залишок складу 6, каса 480, валовий прибуток (виручка 400)", async () => {
		const stock = (await S.report(desk, "Stock Balance Report", { date_from: from, date_to: to, item: [item], warehouse: [warehouse.name] })).find((x) => x.drill_item === item && x.indent === 1);
		expect(stock && [stock.opening_qty, stock.closing_qty], "залишки нового складу").toEqual([0, 6]);
		const cash = await S.report(desk, "Cash Balance Report", { period_from: from, period_to: to, cash_kind: "cash", cash_account: cash_box.name });
		expect(JSON.stringify(cash), "звіт «Залишки грошей»: каса нової організації").toContain("480");
		const gp = (await S.report(desk, "Gross Profit Report", { date_from: from, date_to: to, item })).find((x) => x.item === item);
		expect(gp && [gp.qty, gp.revenue], "продано 4 на 400 без ПДВ").toEqual([4, 400]);
	});
});
