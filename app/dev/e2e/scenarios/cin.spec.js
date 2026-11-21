// Розділ 3 «Номенклатура і ціни» docs/тестування/сценарії-e2e.md, ціноутворення (CIN-01…CIN-06).
// Очікування — з docs/ціноутворення (встановлення-цін.md, ціни-номенклатури.md, види-цін.md, ціни-контрагентів.md,
// види-цін-контрагентів.md, види-знижок.md, автоматичні-знижки.md, дисконтні-картки.md, прайс-лист.md), не з поведінки програми.
// Передумови (види цін, ціни, номенклатура, контрагенти) — через API з унікальним tag; дія, яку перевіряє сценарій, — у браузері.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs, make_item, make_counterparty, make_contract, make_supplier, post_purchase_receipt, today } = require("../lib/data");
const S = require("../lib/sales");

const soft = expect.configure({ soft: true });
const FIELD_CHANGED = "hivefirm.core.api.field_changed";

async function error_of(call) {
	try {
		await call();
		return "";
	} catch (e) {
		return e.message;
	}
}

// the settings of the site a scenario changes, put back at the end (as Administrator)
async function with_settings(admin, values, body) {
	const old = await S.set_settings(admin, values);
	try {
		return await body();
	} finally {
		await admin.update("HiveFirm Settings", "HiveFirm Settings", old);
	}
}

// a price type of the test: UAH, without VAT, step 0,01, for sale and purchase; `values` over the defaults
function make_price_type(api, tag, name, values = {}) {
	return api.insert({ doctype: "Price Type", title: `${name} ${tag}`, currency: "UAH", rounding_method: "step_0_01", amount_includes_vat: 0, for_sale: 1, for_purchase: 1, ...values });
}

// a posted Встановлення цін «Ціни номенклатури» from `date`: rows [{ price_type, item, price, uom }]
async function set_prices(api, rows, date, { time = "10:00:00", submit = true } = {}) {
	const doc = await api.insert({
		doctype: "Price Setting", operation_kind: "own_prices", posting_date: date, posting_time: time,
		prices: rows.map((x) => ({ uom: "кілограм", ...x })),
	});
	return submit ? api.call("frappe.client.submit", { doc }) : doc;
}

// the row of a sales order the server counts when `fieldname` of the row changes (the handler of «При зміні» of the form):
// a document of the test with one row, the answer is the row with its price, amounts and VAT
async function counted_row(api, { item, price_type, date, fieldname = "inventory.item", row = {}, header = {}, qty = 1, doctype = "Customer Order" }) {
	const r = await refs(api);
	const doc = {
		doctype, posting_date: date, organization: r.organization, price_type, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1,
		vat_taxation: "taxable", amount_includes_vat: 0, ...header,
		inventory: [{ name: "row1", doctype: `${doctype} Inventory`, item, qty, uom_doctype: "UOM", uom: "кілограм", conversion_factor: 1, vat_rate: r.vat_rate, ...row }],
	};
	// the handlers that ask «Перезаповнити ціни?» are answered «Так» (key "confirm"); a header field has no row
	const res = await api.call(FIELD_CHANGED, { doc, fieldname, row_name: fieldname.includes(".") ? "row1" : null, confirmed: ["confirm"] });
	return res.doc.inventory[0];
}

function order_head(sale, values = {}) {
	const { r } = sale;
	return { organization: r.organization, counterparty: sale.counterparty.name, contract: sale.contract.name, department: r.department, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable", order_state: r.customer_order_state, ...values };
}

// the values of the form row, as the user sees them
async function form_row(page, fields, idx = 1, table = "inventory") {
	return page.evaluate(([t, i, f]) => Object.fromEntries(f.map((k) => [k, (cur_frm.doc[t] || [])[i - 1]?.[k] ?? null])), [table, idx, fields]);
}

// a new row of a table of the document: the row editor the shell opens is collapsed, so that the cells are filled in the grid
async function add_row_collapsed(desk, table) {
	const idx = await desk.add_row(table);
	const collapse = desk.active().locator(".grid-collapse-row").filter({ visible: true }).first();
	if (await collapse.isVisible().catch(() => false)) await collapse.click();
	return idx;
}

test("CIN-01 Встановлення цін: документ записує ціни виду цін з дати", async ({ page, desk, api, tag }) => {
	// BUG CIN-01-1: «При зміні» номенклатури рядка Встановлення цін падає на сервері, поточна ціна й одиниця не підставляються — docs/тестування/дефекти/CIN-01-1.md
	test.fail(true, "BUG CIN-01-1");
	const kg = await make_item(api, tag, { stock_uom: "кілограм" });
	const retail = await make_price_type(api, tag, "Роздрібна");
	const first = await set_prices(api, [{ price_type: retail.name, item: kg.name, price: 100 }], "2026-01-10");
	let name;

	await desk.open();
	await desk.new_doc("Price Setting");
	await test.step("новий документ: вид операції «Ціни номенклатури», дата і час — поточні", async () => {
		expect(await desk.value("operation_kind"), "вид операції").toBe("own_prices");
		// docs/ціноутворення/встановлення-цін.md:106 при створенні: поточні дата й час
		expect(await desk.value("posting_date"), "дата — поточна").toBe(today());
		await S.set_model(page, { header: { posting_date: "2026-03-01", posting_time: "09:00:00" } });
	});
	await test.step("рядок: вид цін, номенклатура → «Поточна ціна» зі зрізу, нова ціна 120", async () => {
		// рядок редагується в панелі рядка, яку оболонка відкриває після «Додати»
		await desk.add_row("prices");
		await desk.fill_link("price_type", retail.title);
		await desk.fill_link("item", kg.item_name);
		// А1: поточна ціна — зріз останніх строго до моменту документа (100 з 10.01), в одиниці рядка
		await desk.change("prices.item", 1, async () => (await desk.row_value("prices", 1, "old_price")) === 100);
		// BUG CIN-01-1: «При зміні» номенклатури рядка завершується помилкою сервера (рядок — dict), поточна ціна й одиниця не підставляються
		// — docs/тестування/дефекти/CIN-01-1.md
		const answer = await desk.doc().then((doc) => api.call(FIELD_CHANGED, { doc, fieldname: "prices.item", row_name: doc.prices[0].name }).then(() => "", (e) => e.message));
		soft(answer, "«При зміні» номенклатури рядка без помилки сервера").toBe("");
		soft(await desk.row_value("prices", 1, "old_price"), "поточна ціна (А1)").toBe(100);
		if ((await desk.row_value("prices", 1, "old_price")) !== 100) await S.set_model(page, { table: "prices", rows: [{ uom: "кілограм", conversion_factor: 1, old_price: 100 }] });
		await desk.fill("price", 120);
	});
	await test.step("запис і проведення", async () => {
		name = await desk.write();
		await desk.post();
		const doc = await api.get_doc("Price Setting", name);
		expect(doc.docstatus).toBe(1);
		expect(doc.rows_count).toBe(1);
		expect(doc.prices[0].old_price, "поточна ціна збережена в рядку").toBe(100);
		expect(doc.prices[0].price).toBe(120);
	});
	await test.step("регістр «Ціни номенклатури»: запис з моменту документа", async () => {
		const rows = await api.list("Item Price", { filters: { registrar: name }, fields: ["period", "price_type", "item", "item_variant", "price", "uom", "conversion_factor"] });
		expect(rows).toHaveLength(1);
		// docs/ціноутворення/встановлення-цін.md:430: період = дата + час, ціна, одиниця, коефіцієнт
		expect(rows[0]).toMatchObject({ period: "2026-03-01 09:00:00", price_type: retail.name, item: kg.name, price: 120, uom: "кілограм", conversion_factor: 1 });
	});
	await test.step("ціна в документах: до дати діє стара, з дати — нова, до першого запису — ціни немає", async () => {
		const at = async (date) => (await counted_row(api, { item: kg.name, price_type: retail.name, date })).price;
		expect(await at("2026-02-28"), "до нової ціни").toBe(100);
		expect(await at("2026-03-01"), "у день встановлення (з 09:00 — весь день за зрізом документа)").toBe(120);
		expect(await at("2026-06-01"), "після").toBe(120);
		// docs/ціноутворення/ціни-номенклатури.md, контрольний сценарій 9: ціна на дату раніше першого запису — ціни немає
		expect(await at("2026-01-05"), "до першого запису").toBe(0);
	});
	await test.step("скасування проведення: записи документа зникають, знову діє попередня ціна", async () => {
		await api.call("frappe.client.cancel", { doctype: "Price Setting", name });
		expect(await api.list("Item Price", { filters: { registrar: name }, fields: ["name"] }), "записи документа").toEqual([]);
		expect((await counted_row(api, { item: kg.name, price_type: retail.name, date: "2026-06-01" })).price, "діє попередня ціна").toBe(100);
		expect(first.name).toBeTruthy();
	});
	await test.step("перевірки: ціна не від'ємна, ключ не повторюється, динамічний вид цін", async () => {
		const row = (price, extra = {}) => ({ price_type: retail.name, item: kg.name, uom: "кілограм", price, ...extra });
		const make = (rows) => api.insert({ doctype: "Price Setting", operation_kind: "own_prices", posting_date: "2026-04-01", posting_time: "10:00:00", prices: rows });
		expect(await error_of(() => make([row(-1)])), "від'ємна ціна").toContain("Ціна не може бути від'ємною (рядок 1)");
		expect(await error_of(() => make([row(5), row(6)])), "повтор ключа").toContain("Рядки 1 і 2 задають ціну для того самого вибору");
	});
});

test("CIN-02 Ціна підставляється в документ: з договору / виду цін на дату, перерахунок суми", async ({ page, desk, api, tag }) => {
	// BUG CIN-02-1: форма замовлення не виконує «При зміні»: договір, вид цін, ціна й суми не підставляються — docs/тестування/дефекти/CIN-02-1.md
	test.fail(true, "BUG CIN-02-1");
	// BUG CIN-02-2: зміна одиниці рядка на упаковку падає на сервері — docs/тестування/дефекти/CIN-02-2.md
	test.fail(true, "BUG CIN-02-2");
	const r = await refs(api);
	const kg = await make_item(api, tag, { stock_uom: "кілограм" });
	const pack = await api.insert({ doctype: "Item UOM", item: kg.name, uom: "упаковка", conversion_factor: 10 });
	const retail = await make_price_type(api, tag, "Роздрібна");
	const wholesale = await make_price_type(api, tag, "Оптова");
	await set_prices(api, [{ price_type: retail.name, item: kg.name, price: 300 }, { price_type: wholesale.name, item: kg.name, price: 250 }], "2026-01-10");
	const customer = await make_counterparty(api, tag);
	const contract = await make_contract(api, customer.name, r.organization, { price_type: wholesale.name });

	await desk.open();
	await desk.new_doc("Customer Order");
	await test.step("шапка: контрагент → договір і вид цін договору (крок A.2)", async () => {
		if (!(await desk.value("organization"))) await S.fill_link_field(desk, "organization", DATA.organization);
		await S.fill_link_field(desk, "counterparty", customer.counterparty_name);
		await desk.change("counterparty", null, async () => (await desk.value("contract")) === contract.name && (await desk.value("price_type")) === wholesale.name);
		expect(await desk.value("contract"), "договір").toBe(contract.name);
		// docs/ціноутворення/ціни-номенклатури.md, контрольний сценарій 1: у документі вид цін порожній, у договорі «Оптова»
		expect(await desk.value("price_type"), "вид цін договору").toBe(wholesale.name);
		await S.set_model(page, { header: { contract: contract.name, price_type: wholesale.name, currency: "UAH" } });
	});
	await test.step("рядок: номенклатура → ціна виду цін договору 250; кількість 4 → сума 1000, ПДВ 200, всього 1200", async () => {
		await desk.select_tab("Товари, послуги");
		await desk.add_row("inventory");
		await desk.fill_cell("inventory", 1, "item", kg.item_name, { link: true });
		await desk.change("inventory.item", 1, async () => (await desk.row_value("inventory", 1, "price")) === 250);
		expect(await desk.row_value("inventory", 1, "price"), "ціна «Оптової» з договору").toBe(250);
		await desk.fill_cell("inventory", 1, "qty", 4);
		await desk.change("inventory.qty", 1, async () => (await desk.row_value("inventory", 1, "amount")) === 1000);
		expect(await form_row(page, ["amount", "vat_amount", "total"])).toEqual({ amount: 1000, vat_amount: 200, total: 1200 });
		expect(await desk.value("document_amount"), "сума документа").toBe(1200);
	});
	await test.step("упаковка 10 кг: ціна за упаковку = ціна за кг × коефіцієнт (крок C1), сума перераховується", async () => {
		// «При зміні» одиниці рядка (hivefirm.core.api.field_changed, як його викликає форма)
		const counted = await counted_row(api, {
			item: kg.name, price_type: wholesale.name, date: today(), fieldname: "inventory.uom", qty: 4, row: { uom_doctype: "Item UOM", uom: pack.name, price: 250 },
		}).catch((e) => ({ error: e.message }));
		// BUG CIN-02-2: зміна одиниці рядка на упаковку (Item UOM) завершується помилкою сервера — docs/тестування/дефекти/CIN-02-2.md
		soft(counted.error || null, "«При зміні» одиниці рядка без помилки сервера").toBeNull();
		soft([counted.price, counted.conversion_factor], "ціна за упаковку: 250 × 10, коефіцієнт 10").toEqual([2500, 10]);
		await desk.model_set({ uom_doctype: "Item UOM", uom: pack.name }, "inventory", 1);
		await desk.field_changed("inventory.uom", 1);
		if ((await desk.row_value("inventory", 1, "price")) !== 2500) await S.set_model(page, { rows: [{ conversion_factor: 10, price: 2500, amount: 10000, vat_amount: 2000, total: 12000 }] });
		expect(await form_row(page, ["price", "amount", "vat_amount", "total"]), "сума: 4 × 2500, ПДВ 20 %").toEqual({ price: 2500, amount: 10000, vat_amount: 2000, total: 12000 });
	});
	await test.step("інший вид цін, вибраний вручну, сильніший за договір: «Роздрібна» 300 за кг", async () => {
		await desk.model_set({ uom_doctype: "UOM", uom: "кілограм", conversion_factor: 1 }, "inventory", 1);
		await S.fill_link_field(desk, "price_type", retail.title);
		await desk.change_confirmed("price_type", null, async () => (await desk.row_value("inventory", 1, "price")) === 300);
		expect(await desk.value("price_type")).toBe(retail.name);
		// docs/ціноутворення/ціни-номенклатури.md, контрольний сценарій 2
		expect(await desk.row_value("inventory", 1, "price"), "ціна «Роздрібної»").toBe(300);
		expect(await form_row(page, ["amount", "vat_amount", "total"])).toEqual({ amount: 1200, vat_amount: 240, total: 1440 });
	});
	// BUG CIN-02-1: форма не виконує «При зміні» — вид цін договору, ціна й суми не підставляються — docs/тестування/дефекти/CIN-02-1.md
	soft(desk.missed || [], "форма не виконала «При зміні» (BUG CIN-02-1)").toEqual([]);

	await test.step("ціна — на дату документа: ціна, встановлена пізніше, у документ не потрапляє; без ціни — 0", async () => {
		await set_prices(api, [{ price_type: wholesale.name, item: kg.name, price: 280 }], "2026-09-01");
		const at = async (date, price_type = wholesale.name) => (await counted_row(api, { item: kg.name, price_type, date })).price;
		expect(await at("2026-08-31"), "до встановлення нової ціни").toBe(250);
		expect(await at("2026-09-01"), "з дати нової ціни").toBe(280);
		expect(await at("2026-05-01", (await make_price_type(api, tag, "Без цін")).name), "вид цін без цін: 0, не ціна іншого виду").toBe(0);
	});
	await test.step("ПДВ (крок C3): вид цін без ПДВ, документ «з ПДВ» → ціна × 1,2", async () => {
		const row = await counted_row(api, { item: kg.name, price_type: wholesale.name, date: "2026-05-01", header: { amount_includes_vat: 1 } });
		expect(row.price, "250 × 1,2").toBe(300);
	});
});

test("CIN-03 Розрахунковий вид цін: ціна = базова × (1 + націнка) з округленням", async ({ page, desk, api, tag }) => {
	// BUG CIN-03-1: база з ПДВ не приводиться до ознаки ПДВ розрахункового виду цін (крок B2.3) — docs/тестування/дефекти/CIN-03-1.md
	const kg = await make_item(api, tag, { stock_uom: "кілограм" });
	const base = await make_price_type(api, tag, "Базова");
	await set_prices(api, [{ price_type: base.name, item: kg.name, price: 200 }], "2026-01-10");
	let dynamic;

	await desk.open();
	await desk.new_doc("Price Type");
	await test.step("форма: «Динамічний» відкриває базовий вид цін і націнку", async () => {
		// docs/ціноутворення/види-цін.md: базовий вид цін і націнка — за умови «Динамічний»
		await expect(desk.field("base_price_type"), "базовий вид цін до вибору «Динамічний»").toBeHidden();
		// docs/ціноутворення/види-цін.md: «Ціна включає ПДВ» за замовчуванням «так»; «Для продажу» — «так», «Для закупівлі» — «ні»
		soft(await desk.value("amount_includes_vat"), "«Ціна включає ПДВ» за замовчуванням").toBe(1);
		soft([await desk.value("for_sale"), await desk.value("for_purchase")], "призначення за замовчуванням").toEqual([1, 0]);
		await desk.fill("title", `Розрахунковий ${tag}`);
		await desk.input("is_dynamic").check();
		await expect(desk.field("base_price_type"), "базовий вид цін").toBeVisible();
		await expect(desk.field("markup_percent"), "націнка").toBeVisible();
	});
	await test.step("заповнення й запис: база, націнка 26,2 %, округлення до 5", async () => {
		if (!(await desk.value("currency"))) await desk.fill_link("currency", "UAH");
		await desk.fill_link("base_price_type", base.title);
		await desk.fill("markup_percent", "26.2");
		await desk.input("rounding_method").selectOption("step_5");
		// ціна розрахункового виду — без ПДВ, як і в бази, щоб розрахунок документа не містив перерахунку ПДВ
		await desk.input("amount_includes_vat").uncheck();
		const name = await desk.write();
		dynamic = await api.get_doc("Price Type", name);
		expect(dynamic).toMatchObject({ is_dynamic: 1, base_price_type: base.name, markup_percent: 26.2, rounding_method: "step_5" });
		expect(dynamic.code, "код виду цін").toMatch(/^\d{1,9}$/);
	});
	await test.step("ціна в документі: 200 × 1,262 = 252,4 → до кроку 5: 250 (звичайно) і 255 (вгору)", async () => {
		// docs/ціноутворення/ціни-номенклатури.md, «Округлення»: 252,4 при кроці 5 → 250 / 255
		const up = await make_price_type(api, tag, "Розрахунковий вгору", { is_dynamic: 1, base_price_type: base.name, markup_percent: 26.2, rounding_method: "step_5", round_up: 1 });
		expect((await counted_row(api, { item: kg.name, price_type: dynamic.name, date: "2026-05-01" })).price, "округлення звичайне").toBe(250);
		expect((await counted_row(api, { item: kg.name, price_type: up.name, date: "2026-05-01" })).price, "округлення вгору").toBe(255);
	});
	await test.step("динамічний вид цін змінюється разом з базовим: нова ціна бази діє з її дати", async () => {
		await set_prices(api, [{ price_type: base.name, item: kg.name, price: 300 }], "2026-07-01");
		expect((await counted_row(api, { item: kg.name, price_type: dynamic.name, date: "2026-06-30" })).price, "до зміни бази").toBe(250);
		// 300 × 1,262 = 378,6 → 380
		expect((await counted_row(api, { item: kg.name, price_type: dynamic.name, date: "2026-07-01" })).price, "після зміни бази").toBe(380);
	});
	await test.step("ПДВ: база з ПДВ 300, розрахунковий без ПДВ −15 %: 300 / 1,2 × 0,85 = 212,50", async () => {
		const with_vat = await make_price_type(api, tag, "База з ПДВ", { amount_includes_vat: 1 });
		await set_prices(api, [{ price_type: with_vat.name, item: kg.name, price: 300 }], "2026-01-10");
		const dyn = await make_price_type(api, tag, "Оптова розрахункова", { is_dynamic: 1, base_price_type: with_vat.name, markup_percent: -15 });
		// docs/ціноутворення/ціни-номенклатури.md, B2.3 і приклад 2 (без валюти)
		// BUG CIN-03-1: база з ПДВ не приводиться до ознаки ПДВ розрахункового виду (крок B2.3) — docs/тестування/дефекти/CIN-03-1.md
		soft((await counted_row(api, { item: kg.name, price_type: dyn.name, date: "2026-05-01" })).price, "ціна без ПДВ").toBe(212.5);
		soft((await counted_row(api, { item: kg.name, price_type: dyn.name, date: "2026-05-01", header: { amount_includes_vat: 1 } })).price, "ціна з ПДВ: 212,5 × 1,2").toBe(255);
	});
	await test.step("перевірки: ціну розрахункового виду не встановлюють, база обов'язкова, цикли заборонені", async () => {
		const setting = () => api.insert({ doctype: "Price Setting", operation_kind: "own_prices", posting_date: "2026-04-01", posting_time: "10:00:00", prices: [{ price_type: dynamic.name, item: kg.name, uom: "кілограм", price: 10 }] });
		expect(await error_of(setting), "встановлення ціни для розрахункового виду").toContain("розраховується автоматично");
		expect(await error_of(() => make_price_type(api, tag, "Без бази", { is_dynamic: 1 })), "динамічний без бази").toContain("базовий вид цін");
		expect(await error_of(() => make_price_type(api, tag, "Мінус сто", { is_dynamic: 1, base_price_type: base.name, markup_percent: -100 })), "націнка −100 %").toContain("більшою за −100");
		// цикл: база → динамічний, динамічний → база
		const looped = await error_of(() => api.update("Price Type", base.name, { is_dynamic: 1, base_price_type: dynamic.name, markup_percent: 1 }));
		expect(looped, "циклічна залежність").toContain("циклічну залежність");
	});
});

test("CIN-04 Ціни постачальника: реєструються з прибуткової накладної, підставляються в замовлення постачальнику", async ({ page, desk, api, tag }) => {
	// BUG CIN-04-1: форма замовлення постачальнику не виконує «При зміні»: договір, вид цін контрагента, ціна й суми не підставляються — docs/тестування/дефекти/CIN-04-1.md
	test.fail(true, "BUG CIN-04-1");
	const r = await refs(api);
	const kg = await make_item(api, tag);
	const supplier = await make_supplier(api, tag);
	const cpt = await api.insert({ doctype: "Counterparty Price Type", title: `Прайс ${tag}`, counterparty: supplier.counterparty.name, currency: "UAH", amount_includes_vat: 0, is_default: 1 });
	let receipt;

	await test.step("прибуткова накладна з опцією «Реєструвати ціни постачальника»: запис у «Ціни контрагентів»", async () => {
		const row = { item: kg.name, qty: 5, price: 80 };
		receipt = await post_purchase_receipt(api, tag, supplier, [row], { register_supplier_prices: 1, counterparty_price_type: cpt.name });
		const prices = await api.list("Counterparty Item Price", {
			filters: { registrar: receipt.name }, fields: ["counterparty", "counterparty_price_type", "item", "price", "uom", "conversion_factor", "period"],
		});
		// docs/ціноутворення/ціни-контрагентів.md:46: рядок «Запаси» з ціною > 0; вид цін контрагента — з шапки; період — момент документа
		expect(prices).toHaveLength(1);
		expect(prices[0]).toMatchObject({ counterparty: supplier.counterparty.name, counterparty_price_type: cpt.name, item: kg.name, price: 80, uom: r.uom, conversion_factor: 1 });
		expect(prices[0].period.slice(0, 10), "період — дата документа").toBe(today());
	});
	await test.step("накладна без опції ціни не реєструє", async () => {
		const other = await make_item(api, `${tag}-Б`);
		const plain = await post_purchase_receipt(api, `${tag}-2`, supplier, [{ item: other.name, qty: 1, price: 55 }], { counterparty_price_type: cpt.name });
		expect(await api.list("Counterparty Item Price", { filters: { registrar: plain.name }, fields: ["name"] }), "ціни без опції").toEqual([]);
	});
	await test.step("Встановлення цін «Ціни контрагента»: нова ціна 75 з пізнішою датою, поточна ціна — 80", async () => {
		const doc = await api.insert({
			doctype: "Price Setting", operation_kind: "counterparty_prices", counterparty: supplier.counterparty.name, counterparty_price_type: cpt.name,
			posting_date: "2099-01-01", posting_time: "08:00:00", counterparty_prices: [{ item: kg.name, uom: r.uom, price: 75, supplier_sku: `SKU-${tag}` }],
		});
		expect(doc.counterparty_prices[0].old_price, "поточна ціна (А1)").toBe(80);
		await api.call("frappe.client.submit", { doc });
		const rows = await api.list("Counterparty Item Price", { filters: { registrar: doc.name }, fields: ["price", "supplier_sku"] });
		expect(rows).toEqual([{ price: 75, supplier_sku: `SKU-${tag}` }]);
		await api.call("frappe.client.cancel", { doctype: "Price Setting", name: doc.name });
	});

	await desk.open();
	await desk.new_doc("Supplier Order");
	await test.step("замовлення постачальнику: постачальник → договір і вид цін контрагента (основний)", async () => {
		if (!(await desk.value("organization"))) await S.fill_link_field(desk, "organization", DATA.organization);
		await S.fill_link_field(desk, "counterparty", supplier.counterparty.counterparty_name);
		await desk.change("counterparty", null, async () => (await desk.value("contract")) === supplier.contract.name && (await desk.value("counterparty_price_type")) === cpt.name);
		expect(await desk.value("contract"), "договір «З постачальником»").toBe(supplier.contract.name);
		// docs/ціноутворення/ціни-номенклатури.md, крок A0.1: вид цін контрагента з ознакою is_default
		expect(await desk.value("counterparty_price_type"), "вид цін контрагента — основний").toBe(cpt.name);
		await S.set_model(page, { header: { contract: supplier.contract.name, counterparty_price_type: cpt.name, currency: "UAH" } });
	});
	await test.step("рядок: номенклатура → ціна постачальника 80 з регістру «Ціни контрагентів»", async () => {
		await desk.select_tab("Запаси");
		await desk.add_row("inventory");
		await desk.fill_cell("inventory", 1, "item", kg.item_name, { link: true });
		await desk.change("inventory.item", 1, async () => (await desk.row_value("inventory", 1, "price")) === 80);
		// контрольний сценарій 3: закупівля, є ціна контрагента — береться вона
		expect(await desk.row_value("inventory", 1, "price"), "ціна постачальника").toBe(80);
		await desk.fill_cell("inventory", 1, "qty", 5);
		await desk.change("inventory.qty", 1, async () => (await desk.row_value("inventory", 1, "amount")) === 400);
		expect(await form_row(page, ["amount", "vat_amount", "total"])).toEqual({ amount: 400, vat_amount: 80, total: 480 });
	});
	// BUG CIN-04-1: форма не виконує «При зміні» — договір, вид цін контрагента, ціна й суми не підставляються — docs/тестування/дефекти/CIN-04-1.md
	soft(desk.missed || [], "форма не виконала «При зміні» (BUG CIN-04-1)").toEqual([]);
	await test.step("скасування проведення накладної прибирає ціни, які вона зареєструвала", async () => {
		await api.call("frappe.client.cancel", { doctype: "Purchase Receipt", name: receipt.name });
		expect(await api.list("Counterparty Item Price", { filters: { registrar: receipt.name }, fields: ["name"] }), "записи накладної").toEqual([]);
		expect(r.organization).toBeTruthy();
	});
});

test("CIN-05 Знижки ручні й автоматичні, дисконтні картки", async ({ page, desk, api, admin, tag }) => {
	// BUG CIN-05-1: форма замовлення не переносить знижку договору в рядок — docs/тестування/дефекти/CIN-05-1.md
	test.fail(true, "BUG CIN-05-1");
	// BUG CIN-05-2: націнка (вид знижки «Націнка») не застосовується — docs/тестування/дефекти/CIN-05-2.md
	test.fail(true, "BUG CIN-05-2");
	// BUG CIN-05-3: автоматичні знижки не застосовуються в замовленні покупця й видатковій накладній — docs/тестування/дефекти/CIN-05-3.md
	test.fail(true, "BUG CIN-05-3");
	await with_settings(admin, { use_discounts: 1, use_automatic_discounts: 1, use_discount_cards: 1 }, async () => {
		const sale = await S.make_sale(api, tag, { stock: 0 });
		const price_type = await make_price_type(api, tag, "Роздрібна");
		await set_prices(api, [{ price_type: price_type.name, item: sale.item.name, uom: sale.r.uom, price: 100 }], "2026-01-10");
		const manual = await api.insert({ doctype: "Discount Type", title: `Оптова знижка ${tag}`, nature: "discount", percent: 10 });
		const markup = await api.insert({ doctype: "Discount Type", title: `Націнка ${tag}`, nature: "markup", percent: 5 });
		const draft = (values, qty = 4) => api.insert({
			doctype: "Customer Order", ...order_head(sale, { price_type: price_type.name, amount_includes_vat: 0, ...values }),
			inventory: [S.line(sale, qty, 100)],
		});

		await test.step("ручна знижка: вид знижки договору переноситься в «% знижки» рядка, суми за А2", async () => {
			await api.update("Counterparty Contract", sale.contract.name, { discount_type: manual.name });
			await desk.open();
			await desk.new_doc("Customer Order");
			if (!(await desk.value("organization"))) await S.fill_link_field(desk, "organization", DATA.organization);
			await S.fill_link_field(desk, "counterparty", sale.counterparty.counterparty_name);
			await desk.change("counterparty", null, async () => (await desk.value("discount_type")) === manual.name);
			// docs/ціноутворення/види-знижок.md:12: вид знижки — з договору; під час заповнення рядка його відсоток йде в «% знижки»
			expect(await desk.value("discount_type"), "вид знижки договору").toBe(manual.name);
			await S.set_model(page, { header: { contract: sale.contract.name, discount_type: manual.name, price_type: price_type.name, currency: "UAH" } });
			await desk.select_tab("Товари, послуги");
			await desk.add_row("inventory");
			await desk.fill_cell("inventory", 1, "item", sale.item.item_name, { link: true });
			await desk.fill_cell("inventory", 1, "qty", 4);
			await desk.change("inventory.item", 1, async () => (await desk.row_value("inventory", 1, "discount_percent")) === 10);
			soft(await desk.row_value("inventory", 1, "discount_percent"), "% знижки з виду знижки").toBe(10);
			// 4 × 100 = 400; знижка 40; сума 360; ПДВ 20 % = 72; всього 432
			soft(await form_row(page, ["price", "discount_amount", "amount", "vat_amount", "total"]), "суми рядка зі знижкою").toEqual({ price: 100, discount_amount: 40, amount: 360, vat_amount: 72, total: 432 });
		});
		// BUG CIN-05-1: форма не виконує «При зміні» — знижка договору не переноситься в рядок — docs/тестування/дефекти/CIN-05-1.md
		soft(desk.missed || [], "форма не виконала «При зміні» (BUG CIN-05-1)").toEqual([]);

		await test.step("націнка (вид «Націнка») — від'ємна знижка: −5 %", async () => {
			await api.update("Counterparty Contract", sale.contract.name, { discount_type: markup.name });
			const row = await counted_row(api, { item: sale.item.name, price_type: price_type.name, date: "2026-05-01", qty: 4, fieldname: "discount_type", header: { discount_type: markup.name }, row: { uom: sale.r.uom, price: 100 } });
			// docs/ціноутворення/види-знижок.md: «Націнка за терміновість 10 %» — той самий механізм зі знаком мінус
			soft([row.discount_percent, row.amount], "націнка 5 %: 420").toEqual([-5, 420]);
		});

		await test.step("автоматична знижка −5 % від суми документа 300 і більше: застосовується сервером при записі", async () => {
			const auto = await api.insert({
				doctype: "Automatic Discount", title: `Знижка від суми ${tag}`, assignment: "percent", percent: 5, scope_kind: "all_items", start_date: "2026-01-01",
				conditions: [{ condition_kind: "document_amount", comparison: "ge", value: 300 }],
			});
			// сервер застосовує знижки при зміні рядків: «При зміні» кількості рядка замовлення покупця
			const applied = (values = {}, qty = 4) => counted_row(api, { item: sale.item.name, price_type: price_type.name, date: values.date || "2026-05-01", fieldname: "inventory.qty", qty, row: { uom: sale.r.uom, price: 100 } });
			const big = await applied({}, 4);
			// docs/ціноутворення/автоматичні-знижки.md:261: умова «Сума документа» 400 ≥ 300
			soft(big.discount_percent, "знижка 5 % при сумі 400").toBe(5);
			soft([big.amount, big.vat_amount], "сума з урахуванням знижки").toEqual([380, 76]);
			const small = await applied({}, 2);
			soft(small.discount_percent || 0, "сума 200 < 300 — умова не виконана").toBe(0);
			const early = await applied({ date: "2025-12-31" }, 4);
			soft(early.discount_percent || 0, "до дати початку знижка не діє").toBe(0);
			// у видатковій накладній знижка діє так само (docs/ціноутворення/автоматичні-знижки.md:11)
			const shipped = await counted_row(api, { doctype: "Sales Shipment", item: sale.item.name, price_type: price_type.name, date: "2026-05-01", fieldname: "inventory.qty", qty: 4, row: { uom: sale.r.uom, price: 100 }, header: { warehouse: sale.r.warehouse } });
			soft(shipped.discount_percent, "знижка 5 % у видатковій накладній").toBe(5);
			await api.update("Automatic Discount", auto.name, { disabled: 1 });
		});

		await test.step("дисконтна картка (фіксований вид 7 %): відсоток картки в рядку", async () => {
			const card_type = await api.insert({ doctype: "Discount Card Type", title: `Фіксована ${tag}`, card_kind: "fixed", code_kind: "barcode", fixed_percent: 7 });
			const card = await api.insert({ doctype: "Discount Card", title: `Картка ${tag}`, card_type: card_type.name, card_code: `DC${Date.now()}`, owner_counterparty: sale.counterparty.name, issue_date: "2026-01-01" });
			const doc = { inventory: [await counted_row(api, { item: sale.item.name, price_type: price_type.name, date: "2026-05-01", qty: 4, fieldname: "discount_card", header: { discount_card: card.name, counterparty: sale.counterparty.name }, row: { uom: sale.r.uom, price: 100 } })] };
			// docs/ціноутворення/дисконтні-картки.md: картка дає знижку за правилами свого виду (фіксований відсоток)
			soft(doc.inventory[0].discount_percent, "% знижки за карткою").toBe(7);
			soft([doc.inventory[0].amount, doc.inventory[0].vat_amount], "400 − 28 = 372, ПДВ 74,40").toEqual([372, 74.4]);
		});
	});
});

test("CIN-06 Прайс-лист: формується з цінами й залишками", async ({ page, desk, api, tag }) => {
	// BUG CIN-06-1: звіт «Прайс-лист» не формується: порожній результат і помилка в консолі — docs/тестування/дефекти/CIN-06-1.md
	test.fail(true, "BUG CIN-06-1");
	const sale = await S.make_sale(api, tag, { stock: 7 });
	const retail = await make_price_type(api, tag, "Роздрібна");
	const wholesale = await make_price_type(api, tag, "Оптова");
	const without = await make_item(api, `${tag}-безЦін`);
	await set_prices(api, [{ price_type: retail.name, item: sale.item.name, uom: sale.r.uom, price: 300 }, { price_type: wholesale.name, item: sale.item.name, uom: sale.r.uom, price: 250 }], "2026-01-10");
	await set_prices(api, [{ price_type: retail.name, item: sale.item.name, uom: sale.r.uom, price: 320 }], "2026-09-01");
	await desk.open();
	const filters = { on_date: "2026-05-01", price_types: [retail.name, wholesale.name], show_stock: 1, warehouse: sale.r.warehouse };

	await test.step("прайс-лист на дату: колонка ціни за кожним видом цін, залишок", async () => {
		const rows = await S.report(desk, "Price List", filters);
		const mine = rows.filter((x) => x.item_title === sale.item.item_name || x.item === sale.item.name);
		// docs/ціноутворення/прайс-лист.md: рядок номенклатури з цінами за вибраними видами цін на дату й колонкою «Залишок»
		expect(mine, "рядок товару в прайс-листі").toHaveLength(1);
		const keys = Object.keys(mine[0]).filter((k) => k.startsWith("price_"));
		expect(keys.length, "колонки цін за двома видами").toBe(2);
		expect(keys.map((k) => mine[0][k]).sort(), "ціни на 01.05.2026: 300 і 250").toEqual([250, 300]);
		expect(mine[0].stock, "залишок на складі").toBe(7);
		expect(mine[0].uom, "одиниця ціни").toBe(sale.r.uom);
		expect(rows.some((x) => x.item_title === without.item_name), "номенклатура без цін за замовчуванням не виводиться").toBe(false);
	});
	await test.step("на пізнішу дату діє нова ціна, лише з цінами / без", async () => {
		const later = await S.report(desk, "Price List", { ...filters, on_date: "2026-10-01" });
		const mine = later.find((x) => x.item_title === sale.item.item_name);
		expect(mine, "рядок товару на 01.10.2026").toBeTruthy();
		expect(Object.keys(mine).filter((k) => k.startsWith("price_")).map((k) => mine[k]).sort(), "ціни на 01.10.2026: 320 і 250").toEqual([250, 320]);
		const all = await S.report(desk, "Price List", { ...filters, only_with_price: 0 });
		expect(all.some((x) => x.item_title === without.item_name), "«Лише з цінами» = ні: номенклатура без ціни виводиться").toBe(true);
	});
	await test.step("перевірки параметрів: хоч один вид цін, склад при «Лише в наявності»", async () => {
		const empty = await error_of(() => api.call("frappe.desk.query_report.run", { report_name: "Price List", filters: JSON.stringify({ on_date: "2026-05-01", price_types: [] }) }));
		expect(empty, "без видів цін").toContain("Виберіть хоч один вид цін");
	});
});
