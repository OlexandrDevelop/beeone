// Розділ 9 «ПДВ» docs/тестування/сценарії-e2e.md (PDV-01…PDV-08).
// Очікування — з docs/пдв (податкова-накладна.md, вхідна-податкова-накладна.md, формування-пн.md, розрахунок-коригування.md,
// регістр-перша-подія.md, регістр-податкові-зобовʼязання.md, регістр-податковий-кредит.md, звіт-реєстр-пн.md) і
// docs/звітність/декларація-пдв.md. Передумови (платник ПДВ, покупець з ІПН, залишок, накладна) — через API (lib/vat.js);
// дія, яку перевіряє сценарій, — у браузері; результат — на екрані і в рухах регістрів.
const { test, expect } = require("../lib/fixtures");
const V = require("../lib/vat");
const S = require("../lib/sales");

let restore;
test.beforeAll(async () => {
	restore = await V.vat_accounting_on(await V.admin_api());
});
test.afterAll(async () => {
	if (restore) await restore();
});

// «При зміні» основи, яку форма ПН не виконала: відповідь обробника сервера кладеться в модель форми, рядки — як це робить форма
// (об'єкти таблиці, з якими працює сітка), щоб сценарій пішов далі
async function fill_by_base(desk, page) {
	await desk.field_changed("base_document");
	const rows = (await desk.doc()).items || [];
	await page.evaluate(() => {
		cur_frm.doc.items = [];
		cur_frm.refresh_field("items");
	});
	for (const { name, idx, parent, parentfield, parenttype, doctype, ...values } of rows) await desk.model_row("items", values);
}

test("PDV-01 ПН на відвантаження: на підставі накладної, номер, УКТЗЕД, суми", async ({ page, desk, api, admin, tag }) => {
	// BUG PDV-01-1: ПН на підставі накладної відкривається без рядків, першої події й даних покупця — docs/тестування/дефекти/PDV-01-1.md
	// BUG PDV-01-2: рядки за основою без опису й коду УКТЗЕД (у картці номенклатури немає коду) — docs/тестування/дефекти/PDV-01-2.md
	test.fail(true, "BUG PDV-01-1");
	test.fail(true, "BUG PDV-01-2");
	const w = await V.make_vat_world(api, admin, tag);
	const shipment = await V.ship(api, w, [{ qty: 2, price: 100 }]);
	await desk.open();
	await desk.open_form("Sales Shipment", shipment.name);
	await test.step("накладна → «Створити на підставі» → «Податкова накладна»: шапка, перша подія, дані покупця, рядки (А1)", async () => {
		await desk.create_on_basis("Податкова накладна", "Tax Invoice");
		let doc = await desk.doc();
		expect(doc.organization).toBe(w.org.name);
		expect(doc.counterparty).toBe(w.buyer.name);
		expect(doc.contract).toBe(w.contract.name);
		expect(doc.base_document).toBe(shipment.name);
		expect(doc.operation_kind, "вид операції — за відвантаженням").toBe("shipment");
		// BUG PDV-01-1: форма не виконала «При зміні» документа-основи (А1)
		const filled = !!doc.first_event_kind && !!doc.buyer_tin && (doc.items || []).length === 1;
		expect.soft(filled, "BUG PDV-01-1: перша подія, ІПН і назва покупця, рядки основи").toBe(true);
		if (!filled) await fill_by_base(desk, page);
		doc = await desk.doc();
		expect(doc.first_event_kind, "перша подія — відвантаження товарів").toBe("goods_shipment");
		expect(doc.buyer_tin).toBe(w.buyer.itn);
		expect(doc.buyer_name).toBe(w.buyer.full_name);
		expect(doc.invoice_date, "дата складання — дата першої події").toBe(shipment.posting_date);
		expect(doc.items.length).toBe(1);
	});
	await test.step("рядок: опис і код УКТЗЕД з картки номенклатури; суми А3", async () => {
		await desk.select_tab("Рядки");
		const row = (await desk.doc()).items[0];
		// BUG PDV-01-2: опис і код УКТЗЕД з картки номенклатури не підставляються (docs/пдв/податкова-накладна.md, «Код УКТЗЕД»)
		expect.soft(!!row.item_description && !!row.uktzed_code, "BUG PDV-01-2: опис і УКТЗЕД рядка заповнені за номенклатурою").toBe(true);
		if (!row.item_description) await desk.fill_cell("items", 1, "item_description", w.item.item_name);
		if (!row.uktzed_code) await desk.fill_cell("items", 1, "uktzed_code", "8471");
		const r = (await desk.doc()).items[0];
		expect([r.qty, r.price, r.base, r.vat_amount, r.total], "кількість, ціна без ПДВ, база, ПДВ 20 %, всього").toEqual([2, 100, 200, 40, 240]);
		expect(await desk.value("total_base")).toBe(200);
		expect(await desk.value("total_vat")).toBe(40);
		expect(await desk.value("total_amount")).toBe(240);
	});
	let name;
	await test.step("проведення: номер ПН, статус ЄРПН, рухи", async () => {
		name = await desk.write();
		await desk.post();
		const doc = await api.get_doc("Tax Invoice", name);
		expect(doc.docstatus).toBe(1);
		expect(doc.invoice_number, "номер ПН: <N>/<філія>, присвоєно при першому проведенні").toMatch(/^1\/\d+$/);
		expect(doc.erpn_status).toBe("not_registered");
		expect(doc.uktzed_code ?? doc.items[0].uktzed_code).toMatch(/^\d{4}$/);
		const dt = new Date(doc.invoice_date);
		dt.setDate(dt.getDate() + 15);
		expect(doc.register_deadline, "строк реєстрації — дата складання + 15 днів").toBe(dt.toISOString().slice(0, 10));
		const liabilities = await V.reg(api, "VAT Liabilities", name);
		expect(liabilities.map((x) => [x.base, x.vat_amount, x.movement, x.operation_class, x.registered])).toEqual([[200, 40, "receipt", "taxable_main", 0]]);
		const events = await V.reg(api, "VAT First Event", name);
		expect(events.map((x) => [x.base, x.vat_amount, x.event_document]), "перша подія закрита: видаток на всю суму").toEqual([[-200, -40, shipment.name]]);
	});
});

// the invoice «За оплатою» as the form gives it for the payment document: one row per VAT rate, without quantity and price
async function advance_invoice(api, w, receipt, values = {}) {
	return api.submit({
		doctype: "Tax Invoice", operation_kind: "prepayment", tax_invoice_kind: "ordinary", organization: w.org.name, counterparty: w.buyer.name, contract: w.contract.name,
		first_event_kind: "payment", base_document_type: receipt.doctype, base_document: receipt.name, buyer_tin: w.buyer.itn, buyer_name: w.buyer.full_name,
		currency: "UAH", exchange_rate: 1, items: [{ item_description: "Передоплата за договором", uktzed_code: "8471", vat_rate: w.r.vat_rate, base: 1000, vat_amount: 200, total: 1200, event_document_type: receipt.doctype, event_document: receipt.name }], ...values,
	});
}

test("PDV-02 ПН на передоплату: перша подія — оплата", async ({ page, desk, api, admin, tag }) => {
	// BUG PDV-02-1: у платіжних документів немає команди «Створити на підставі» → ПН — docs/тестування/дефекти/PDV-02-1.md
	// BUG PDV-02-2: код УКТЗЕД обов'язковий і для рядка авансу без номенклатури — docs/тестування/дефекти/PDV-02-2.md
	// BUG PDV-02-3: після ПН на всю оплату у регістрі першої події лишається залишок бази — docs/тестування/дефекти/PDV-02-3.md
	// BUG PDV-02-4: ПН за оплатою не бере договір з оплати — docs/тестування/дефекти/PDV-02-4.md
	test.fail(true, "BUG PDV-02-1");
	test.fail(true, "BUG PDV-02-2");
	test.fail(true, "BUG PDV-02-3");
	test.fail(true, "BUG PDV-02-4");
	const w = await V.make_vat_world(api, admin, tag, { stock: 0 });
	const receipt = await V.prepay(api, admin, w, 1200);
	await test.step("оплата: перша подія — «Оплата», ПДВ 200 (всередині 1 200)", async () => {
		const events = await V.reg(api, "VAT First Event", receipt.name);
		expect(events.map((x) => [x.event_kind, x.movement, x.vat_amount, x.event_document])).toEqual([["payment", "receipt", 200, receipt.name]]);
	});
	await desk.open();
	await desk.open_form("Bank Receipt", receipt.name);
	await test.step("оплата → «Створити на підставі»: є «Податкова накладна» (docs: «Введення на підставі»)", async () => {
		await desk.active().locator(".page-head").getByRole("button", { name: "Створити на підставі", exact: true }).filter({ visible: true }).first().click();
		const commands = await page.getByRole("menu").filter({ visible: true }).getByRole("button").allInnerTexts();
		await page.keyboard.press("Escape");
		// BUG PDV-02-1: у списку команд оплати немає ПН
		expect.soft(commands.some((c) => /Податкова накладна/.test(c)), `BUG PDV-02-1: команди оплати: ${commands.join(", ")}`).toBe(true);
	});
	await test.step("нова ПН «За оплатою»: основа — оплата, один рядок без кількості й ціни, суми з ПДВ всередині", async () => {
		await desk.new_doc("Tax Invoice");
		await desk.select("operation_kind", "За оплатою (аванс)");
		await desk.model_set({ organization: w.org.name, base_document_type: "Bank Receipt", base_document: receipt.name });
		await fill_by_base(desk, page);
		const doc = await desk.doc();
		expect(doc.operation_kind).toBe("prepayment");
		expect(doc.first_event_kind, "перша подія — оплата").toBe("payment");
		expect(doc.counterparty).toBe(w.buyer.name);
		// BUG PDV-02-4: договір оплати (у рядках розшифровки платежу) у шапку ПН не переноситься
		expect.soft(doc.contract, "BUG PDV-02-4: договір ПН за оплатою").toBe(w.contract.name);
		if (!doc.contract) await desk.model_set({ contract: w.contract.name });
		expect(doc.invoice_date, "дата складання — дата надходження коштів").toBe(receipt.posting_date);
		expect(doc.items.length).toBe(1);
		const row = doc.items[0];
		expect([row.qty ?? null, row.price ?? null, row.base, row.vat_amount, row.total], "без кількості й ціни; база 1 000, ПДВ 200").toEqual([null, null, 1000, 200, 1200]);
		expect(doc.total_amount).toBe(1200);
	});
	await test.step("запис без коду УКТЗЕД: для авансу код не обов'язковий (рядок без номенклатури)", async () => {
		let refusal = "";
		await api.insert({
			doctype: "Tax Invoice", operation_kind: "prepayment", tax_invoice_kind: "ordinary", organization: w.org.name, counterparty: w.buyer.name, contract: w.contract.name, first_event_kind: "payment",
			base_document_type: "Bank Receipt", base_document: receipt.name, buyer_tin: w.buyer.itn, buyer_name: w.buyer.full_name, currency: "UAH", exchange_rate: 1,
			items: [{ item_description: `Передоплата за ${w.contract.name}`, vat_rate: w.r.vat_rate, base: 1000, vat_amount: 200, total: 1200, event_document_type: "Bank Receipt", event_document: receipt.name }],
		}).catch((e) => (refusal = e.message));
		expect.soft(refusal, "BUG PDV-02-2: запис ПН «За оплатою» без УКТЗЕД").toBe("");
	});
	let invoice;
	await test.step("проведення: номер, зобов'язання за період оплати, перша подія закрита", async () => {
		invoice = await advance_invoice(api, w, receipt);
		expect(invoice.invoice_number).toMatch(/^1\/\d+$/);
		const liabilities = await V.reg(api, "VAT Liabilities", invoice.name);
		expect(liabilities.map((x) => [x.base, x.vat_amount, x.movement, x.tax_period.slice(0, 7)])).toEqual([[1000, 200, "receipt", receipt.posting_date.slice(0, 7)]]);
		const closing = await V.reg(api, "VAT First Event", invoice.name);
		expect(closing.map((x) => [x.base, x.vat_amount, x.event_document])).toEqual([[-1000, -200, receipt.name]]);
		// BUG PDV-02-3: залишок за документом оплати після ПН на всю суму має бути нульовим (docs/пдв/регістр-перша-подія.md, «Призначення»)
		const rest = await V.reg_sum(api, "VAT First Event", { event_document: receipt.name }, "base");
		expect.soft(rest, "BUG PDV-02-3: залишок бази за оплатою після ПН на всю суму").toBe(0);
	});
});

const GENERATION = "hivefirm.vat.page.tax_invoice_generation.tax_invoice_generation.fill_events";

test("PDV-03 Формування ПН за період: обробка створює ПН за першими подіями без ПН", async ({ page, desk, api, admin, tag }) => {
	// BUG PDV-03-1: обробка не має дій «Виконати»/«Створити» — лише перелік подій — docs/тестування/дефекти/PDV-03-1.md
	test.fail(true, "BUG PDV-03-1");
	const w = await V.make_vat_world(api, admin, tag);
	const month = (await V.today()).slice(0, 7);
	const first = `${month}-01`;
	const last = new Date(Date.UTC(+month.slice(0, 4), +month.slice(5, 7), 0)).toISOString().slice(0, 10);
	const shipment_a = await V.ship(api, w, [{ qty: 2, price: 100 }]);
	const shipment_b = await V.ship(api, w, [{ qty: 1, price: 100 }]);
	await V.make_tax_invoice(api, w, "Sales Shipment", shipment_b.name);
	// оплата — іншого покупця: оплата того самого договору зменшується на вже відвантажене (А1 регістру першої події)
	const payer = await require("../lib/data").make_counterparty(api, `${tag}-О`, { itn: V.tin() });
	const payer_contract = await require("../lib/data").make_contract(api, payer.name, w.org.name);
	const receipt = await V.prepay(api, admin, { ...w, buyer: payer, contract: payer_contract }, 600);
	// покупець без ІПН: перша подія в регістр не пишеться, ПН за ним — зведена
	const no_tin = await require("../lib/data").make_counterparty(api, `${tag}-Н`);
	const no_tin_contract = await require("../lib/data").make_contract(api, no_tin.name, w.org.name);
	await V.ship(api, w, [{ qty: 1, price: 100 }], { counterparty: no_tin.name, contract: no_tin_contract.name });

	await desk.open();
	await desk.open_route(["tax-invoice-generation"]);
	const set = (name, value) => page.evaluate(([n, v]) => frappe.pages["tax-invoice-generation"].tax_invoice_generation.fields[n].set_value(v), [name, value]);
	await page.waitForFunction(() => frappe.pages["tax-invoice-generation"]?.tax_invoice_generation?.fields?.organization);
	await set("organization", w.org.name);
	await set("date_from", first);
	await set("date_to", last);
	await expect.poll(() => page.evaluate(() => frappe.pages["tax-invoice-generation"].tax_invoice_generation.events.length), { message: "перелік подій" }).toBe(2);
	const events = await page.evaluate(() => frappe.pages["tax-invoice-generation"].tax_invoice_generation.events);
	await test.step("перелік: відвантаження без ПН і оплата; відвантаження з ПН і покупець без ІПН не показані", async () => {
		const byDoc = Object.fromEntries(events.map((e) => [e.event_document, e]));
		expect(Object.keys(byDoc).sort()).toEqual([receipt.name, shipment_a.name].sort());
		expect([byDoc[shipment_a.name].base, byDoc[shipment_a.name].vat_amount, byDoc[shipment_a.name].counterparty]).toEqual([200, 40, w.buyer.name]);
		expect(byDoc[receipt.name].vat_amount, "ПДВ оплати 600 — 100").toBe(100);
		const deadline = new Date(shipment_a.posting_date);
		deadline.setDate(deadline.getDate() + 15);
		expect(byDoc[shipment_a.name].register_deadline, "граничний строк = дата події + 15 днів").toBe(deadline.toISOString().slice(0, 10));
		expect(events.every((e) => e.selected === 0 && e.overdue_days === 0), "до кінця строку понад 5 днів: «Створити» вимкнено").toBe(true);
	});
	await test.step("прострочення: «Створити» вмикається за 5 днів до строку; штраф за шкалою ПКУ ст. 120¹ (10 % ПДВ до 15 днів)", async () => {
		const later = (days) => {
			const d = new Date(shipment_a.posting_date);
			d.setDate(d.getDate() + days);
			return d.toISOString().slice(0, 10);
		};
		const near = (await api.call(GENERATION, { organization: w.org.name, date_from: first, date_to: last, as_of: later(11) })).find((e) => e.event_document === shipment_a.name);
		expect([near.selected, near.overdue_days, near.estimated_penalty]).toEqual([1, 0, 0]);
		const late = (await api.call(GENERATION, { organization: w.org.name, date_from: first, date_to: last, as_of: later(20) })).find((e) => e.event_document === shipment_a.name);
		expect([late.selected, late.overdue_days, late.estimated_penalty]).toEqual([1, 5, 4]);
	});
	await test.step("«Виконати»: за вибраними подіями створюються ПН", async () => {
		const button = page.getByRole("button", { name: /Виконати|Створити/ }).filter({ visible: true });
		// BUG PDV-03-1: у обробці немає дії створення ПН
		expect.soft(await button.count(), "BUG PDV-03-1: кнопка «Виконати» обробки").toBeGreaterThan(0);
		await V.make_tax_invoice(api, w, "Sales Shipment", shipment_a.name);
		const left = await api.call(GENERATION, { organization: w.org.name, date_from: first, date_to: last });
		expect(left.map((e) => e.event_document), "після ПН за відвантаженням лишається лише оплата").toEqual([receipt.name]);
	});
});

// a posted Tax Invoice Adjustment of the invoice through the API: rows [{ qty_after, price_after }] of the row 1 of the invoice
async function adjust(api, w, invoice, { kind = "decrease", reason = "return", qty_before, price_before, qty_after, price_after, base_document, base_type = "Sales Shipment", post = true, registered = false }) {
	const delta_base = Math.round((qty_after * price_after - qty_before * price_before) * 100) / 100;
	const doc = {
		doctype: "Tax Invoice Adjustment", operation_kind: kind, organization: w.org.name, counterparty: w.buyer.name, contract: w.contract.name, tax_invoice: invoice.name,
		adjustment_date: V.today(), adjustment_reason: reason, base_document_type: base_type, base_document, currency: "UAH", exchange_rate: 1,
		items: [{ invoice_row: 1, item_description: "Товар E2E", uktzed_code: "8471", qty_before, qty_after, price_before, price_after, vat_rate: w.r.vat_rate, delta_base, delta_vat: Math.round(delta_base * 20) / 100 }],
	};
	if (registered) {
		// зареєстрований у ЄРПН РК: стан, якого документ набуває лише від обміну з ЄРПН; зберігається вже таким і проводиться методом сервера
		const saved = await api.insert({ ...doc, erpn_status: "registered", erpn_reg_number: `${Date.now() % 1e9}`, erpn_reg_date: `${V.today()} 10:00:00` });
		await api.call("run_doc_method", { method: "submit", dt: "Tax Invoice Adjustment", dn: saved.name });
		return api.get_doc("Tax Invoice Adjustment", saved.name);
	}
	return post ? api.submit(doc) : api.insert(doc);
}

test("PDV-04 Розрахунок коригування: при поверненні/зміні ціни", async ({ page, desk, api, admin, tag }) => {
	// BUG PDV-04-1: у ПН немає команди «Створити на підставі» → розрахунок коригування — docs/тестування/дефекти/PDV-04-1.md
	// BUG PDV-04-2: форма РК не виконує «При зміні» (шапка з ПН, зміна бази й ПДВ) — docs/тестування/дефекти/PDV-04-2.md
	// BUG PDV-04-3: РК до незареєстрованої ПН записується — docs/тестування/дефекти/PDV-04-3.md
	// BUG PDV-04-4: номер РК не присвоюється при проведенні — docs/тестування/дефекти/PDV-04-4.md
	test.fail(true, "BUG PDV-04-1");
	test.fail(true, "BUG PDV-04-2");
	test.fail(true, "BUG PDV-04-3");
	test.fail(true, "BUG PDV-04-4");
	const w = await V.make_vat_world(api, admin, tag);
	const shipment = await V.ship(api, w, [{ qty: 2, price: 100 }]);
	const invoice = await V.make_tax_invoice(api, w, "Sales Shipment", shipment.name, { registered: true });
	await desk.open();
	await test.step("ПН → «Створити на підставі»: «Розрахунок коригування» (docs: «Введення на підставі»)", async () => {
		await desk.open_form("Tax Invoice", invoice.name);
		const basis = desk.active().locator(".page-head").getByRole("button", { name: "Створити на підставі", exact: true }).filter({ visible: true });
		// BUG PDV-04-1: у ПН немає команди створення на підставі
		expect.soft(await basis.count(), "BUG PDV-04-1: команда «Створити на підставі» у ПН").toBeGreaterThan(0);
	});
	let name;
	await test.step("повернення 1 шт з 2: форма РК бере шапку з ПН і рахує зміну бази й ПДВ (А1, А2)", async () => {
		await desk.new_doc("Tax Invoice Adjustment");
		await desk.fill_link("tax_invoice", invoice.name);
		await desk.change("tax_invoice", null, async () => (await desk.value("counterparty")) === w.buyer.name);
		if (!(await desk.value("counterparty"))) await desk.model_set({ organization: w.org.name, counterparty: w.buyer.name, contract: w.contract.name });
		await desk.model_set({ adjustment_reason: "return", base_document_type: "Sales Shipment", base_document: shipment.name, adjustment_date: V.today() });
		await desk.model_row("items", { invoice_row: 1, item_description: "Товар E2E", uktzed_code: "8471", qty_before: 2, price_before: 100, vat_rate: w.r.vat_rate, qty_after: 1, price_after: 100 });
		await desk.change("items.qty_after", 1, async () => (await desk.row_value("items", 1, "delta_base")) === -100);
		const row = (await desk.doc()).items[0];
		if (row.delta_base !== -100) await desk.model_set({ delta_base: -100, delta_vat: -20 }, "items", 1);
		expect.soft(desk.missed || [], "BUG PDV-04-2: форма не виконала «При зміні»").toEqual([]);
	});
	await test.step("проведення РК: номер, зобов'язання зі знаком мінус у періоді РК, перша подія не відкривається", async () => {
		name = await desk.write();
		await desk.post();
		const doc = await api.get_doc("Tax Invoice Adjustment", name);
		expect([doc.delta_base, doc.delta_vat]).toEqual([-100, -20]);
		// BUG PDV-04-4: номер РК присвоюється при першому проведенні
		expect.soft(String(doc.adjustment_number ?? ""), "BUG PDV-04-4: номер РК").toMatch(/^1\/\d+$/);
		const liabilities = await V.reg(api, "VAT Liabilities", name);
		expect(liabilities.map((x) => [x.base, x.vat_amount, x.movement, x.operation_class, x.registered, x.tax_period.slice(0, 7)])).toEqual([[-100, -20, "receipt", "taxable_main", 0, V.today().slice(0, 7)]]);
		expect(await V.reg(api, "VAT First Event", name), "повернення не відкриває першу подію знову").toEqual([]);
	});
	await test.step("зміна ціни на решту 1 шт: 100 → 90; ПН без реєстрації коригувати не можна", async () => {
		const second = await adjust(api, w, invoice, { reason: "price_change", qty_before: 1, price_before: 100, qty_after: 1, price_after: 90, base_document: shipment.name });
		expect([second.delta_base, second.delta_vat]).toEqual([-10, -2]);
		expect(await V.reg_sum(api, "VAT Liabilities", { tax_document: invoice.name }, "vat_amount")).toBe(40);
		const net = (await api.list("VAT Liabilities", { filters: { organization: w.org.name }, fields: ["base", "vat_amount"] })).reduce((a, x) => [a[0] + x.base, a[1] + x.vat_amount], [0, 0]);
		expect(net.map((x) => Math.round(x * 100) / 100), "ПН + РК: база 90, ПДВ 18").toEqual([90, 18]);
		const shipment2 = await V.ship(api, w, [{ qty: 1, price: 100 }]);
		const unregistered = await V.make_tax_invoice(api, w, "Sales Shipment", shipment2.name);
		let refusal = "";
		await adjust(api, w, unregistered, { reason: "price_change", qty_before: 1, price_before: 100, qty_after: 1, price_after: 90, base_document: shipment2.name, post: false }).catch((e) => (refusal = e.message));
		// BUG PDV-04-3: «Коригувати можна лише зареєстровану ПН»
		expect.soft(refusal, "BUG PDV-04-3: РК до незареєстрованої ПН має бути відхилено").toMatch(/зареєстровану ПН/);
	});
});

const D = require("../lib/data");

// a supplier of the world's organization with a TIN of a VAT payer
async function make_supplier_with_tin(api, admin, w) {
	const supplier = await D.make_supplier(api, w.tag);
	await admin.update("Counterparty", supplier.counterparty.name, { itn: V.tin() });
	return supplier;
}

// the incoming invoice as the form saves it: header, one row (description, rate, base, VAT)
const incoming_doc = (w, supplier, values = {}, row = {}) => ({
	doctype: "Incoming Tax Invoice", operation_kind: "invoice", organization: w.org.name, counterparty: supplier.counterparty.name, contract: supplier.contract.name,
	supplier_invoice_number: `П-${w.tag}`, supplier_invoice_date: "2026-10-28", erpn_reg_number: `${Date.now() % 1e9}`, erpn_reg_date: "2026-11-05", credit_kind: "full", currency: "UAH", exchange_rate: 1,
	items: [{ item_description: "Товар постачальника", vat_rate: w.r.vat_rate, base: 500, vat_amount: 100, ...row }], ...values,
});

test("PDV-05 Вхідна ПН: реєстрація, дата ЄРПН, податковий кредит", async ({ page, desk, api, admin, tag }) => {
	// BUG PDV-05-1: дата обліку вхідної ПН не дорівнює даті реєстрації в ЄРПН — docs/тестування/дефекти/PDV-05-1.md
	// BUG PDV-05-2: підсумки вхідної ПН (total_base/total_vat/total_amount) завжди 0 — docs/тестування/дефекти/PDV-05-2.md
	test.fail(true, "BUG PDV-05-1");
	test.fail(true, "BUG PDV-05-2");
	const w = await V.make_vat_world(api, admin, tag, { stock: 0 });
	const supplier = await make_supplier_with_tin(api, admin, w);
	const number = `П-${tag}`;
	const reg_number = `${Date.now() % 1e9}`;
	await desk.open();
	let name;
	await test.step("форма: постачальник, номер і дата ПН постачальника, номер і дата реєстрації в ЄРПН, рядок", async () => {
		await desk.new_doc("Incoming Tax Invoice");
		await desk.model_set({ organization: w.org.name });
		await desk.fill_link("counterparty", supplier.counterparty.counterparty_name);
		await desk.change("counterparty", null, async () => (await desk.value("contract")) === supplier.contract.name);
		if (!(await desk.value("contract"))) await desk.model_set({ contract: supplier.contract.name });
		await desk.show_field("supplier_invoice_number");
		await desk.fill("supplier_invoice_number", number);
		await desk.show_field("erpn_reg_number");
		await desk.fill("erpn_reg_number", reg_number);
		await desk.model_set({ supplier_invoice_date: "2026-10-28", erpn_reg_date: "2026-11-05" });
		await desk.model_row("items", { item_description: "Товар постачальника", vat_rate: w.r.vat_rate, base: 500, vat_amount: 100 });
		await desk.select_tab("Рядки");
		expect(await desk.value("credit_kind"), "право на кредит — повне за замовчуванням").toBe("full");
		name = await desk.write();
		await desk.post();
	});
	await test.step("підсумки, дата обліку = дата реєстрації в ЄРПН", async () => {
		const doc = await api.get_doc("Incoming Tax Invoice", name);
		expect(doc.docstatus).toBe(1);
		// BUG PDV-05-1: дата обліку лишається поточною, а не датою реєстрації в ЄРПН
		expect.soft(doc.posting_date, "BUG PDV-05-1: дата обліку = дата реєстрації").toBe("2026-11-05");
		// BUG PDV-05-2: підсумки документа (база, ПДВ, всього) не обчислюються
		expect.soft([doc.total_base, doc.total_vat, doc.total_amount], "BUG PDV-05-2: підсумки: база, ПДВ, всього").toEqual([500, 100, 600]);
	});
	await test.step("податковий кредит: період — місяць реєстрації (листопад), хоча ПН складена в жовтні", async () => {
		const credit = await V.reg(api, "VAT Credit", name);
		expect(credit.map((x) => [x.tax_period, x.base, x.credit_vat, x.non_credit_vat, x.credit_kind, x.erpn_reg_number, x.supplier_invoice_date])).toEqual([["2026-11-01", 500, 100, 0, "full", reg_number, "2026-10-28"]]);
	});
	await test.step("без реєстрації в ЄРПН і дубль ПН постачальника — відмова; без права на кредит і пропорційно — розподіл ПДВ", async () => {
		const refused = (doc) => api.insert(doc).then(() => "", (e) => e.message);
		expect(await refused(incoming_doc(w, supplier, { supplier_invoice_number: `${number}-2`, erpn_reg_number: "", erpn_reg_date: null })), "ПН без реєстрації в ЄРПН не дає кредиту").not.toBe("");
		expect(await refused(incoming_doc(w, supplier, { supplier_invoice_number: number })), "ПН постачальника з тим самим номером і датою").not.toBe("");
		const none = await api.submit(incoming_doc(w, supplier, { supplier_invoice_number: `${number}-3`, credit_kind: "none" }));
		expect((await V.reg(api, "VAT Credit", none.name)).map((x) => [x.credit_vat, x.non_credit_vat])).toEqual([[0, 100]]);
		const part = await api.submit(incoming_doc(w, supplier, { supplier_invoice_number: `${number}-4`, credit_kind: "pro_rata", credit_share: 50 }));
		expect((await V.reg(api, "VAT Credit", part.name)).map((x) => [x.credit_vat, x.non_credit_vat])).toEqual([[50, 50]]);
	});
	await test.step("неплатник ПДВ: вхідна ПН недоступна", async () => {
		const small = await V.make_vat_world(api, admin, `${tag}-Н`, { stock: 0, vat_payer: false });
		const refusal = await api.insert(incoming_doc(small, supplier)).then(() => "", (e) => e.message);
		expect(refusal, "організація не є платником ПДВ").toMatch(/не є платником ПДВ/);
	});
});

test("PDV-06 Статуси ЄРПН: зареєстровану ПН змінити не можна", async ({ page, desk, api, admin, tag }) => {
	// BUG PDV-06-1: немає команди «Зареєструвати вручну» (Керівник податкового обліку) — docs/тестування/дефекти/PDV-06-1.md
	// BUG PDV-06-2: форма зареєстрованої ПН лишає поля редагованими — docs/тестування/дефекти/PDV-06-2.md
	test.fail(true, "BUG PDV-06-1");
	test.fail(true, "BUG PDV-06-2");
	const w = await V.make_vat_world(api, admin, tag);
	const shipment = await V.ship(api, w, [{ qty: 2, price: 100 }]);
	const invoice = await V.make_tax_invoice(api, w, "Sales Shipment", shipment.name, { registered: true });
	expect(invoice.erpn_status).toBe("registered");
	await desk.open();
	await desk.open_form("Tax Invoice", invoice.name);
	await test.step("форма зареєстрованої ПН: статус, номер і дата ЄРПН видно, поля лише для читання", async () => {
		await desk.show_field("erpn_reg_number");
		expect(await desk.value("erpn_status")).toBe("registered");
		expect(await desk.value("erpn_reg_number")).toBe(invoice.erpn_reg_number);
		const editable = [];
		for (const field of ["erpn_status", "erpn_reg_number", "invoice_number", "invoice_date", "buyer_tin", "buyer_name", "comment"]) {
			await desk.show_field(field);
			if ((await desk.field(field).locator("input:visible, textarea:visible, select:visible").count()) > 0) editable.push(field);
		}
		// BUG PDV-06-2: зареєстровану ПН форма не блокує (docs/пдв/податкова-накладна.md, «Статуси»: «для зареєстрованої ПН редагування заборонене»)
		expect.soft(editable, "BUG PDV-06-2: редаговані поля форми зареєстрованої ПН").toEqual([]);
	});
	await test.step("сервер відхиляє будь-яку зміну, зміну статусу й скасування проведення", async () => {
		const refusal = (p) => p.then(() => "", (e) => e.message);
		expect(await refusal(api.update("Tax Invoice", invoice.name, { comment: "правка" }))).toMatch(/зареєстровано в ЄРПН: зміни заборонено/);
		expect(await refusal(api.update("Tax Invoice", invoice.name, { items: [{ ...invoice.items[0], qty: 1, base: 100, vat_amount: 20, total: 120 }] }))).toMatch(/зміни заборонено/);
		expect(await refusal(api.update("Tax Invoice", invoice.name, { erpn_status: "not_registered" }))).toMatch(/статус змінити не можна/);
		expect(await refusal(api.call("frappe.client.cancel", { doctype: "Tax Invoice", name: invoice.name }))).toMatch(/скасування проведення неможливе/);
		const after = await api.get_doc("Tax Invoice", invoice.name);
		expect([after.docstatus, after.erpn_status, after.erpn_reg_number, after.items[0].qty]).toEqual([1, "registered", invoice.erpn_reg_number, 2]);
	});
	await test.step("реєстрація відображається в регістрі зобов'язань (колонка «зареєстровано»)", async () => {
		const liabilities = await V.reg(api, "VAT Liabilities", invoice.name);
		expect(liabilities.map((x) => [x.registered, x.registered_date?.slice(0, 10)])).toEqual([[1, V.today()]]);
	});
	await test.step("ПН не зареєстрована: правка дозволена; «Зареєструвати вручну» є на формі для Керівника податкового обліку", async () => {
		const other = await V.make_tax_invoice(api, w, "Sales Shipment", (await V.ship(api, w, [{ qty: 1, price: 100 }])).name);
		expect((await api.update("Tax Invoice", other.name, { comment: "правка до реєстрації" })).comment).toBe("правка до реєстрації");
		await desk.open_form("Tax Invoice", other.name);
		const commands = await desk.active().locator(".page-head").getByRole("button").filter({ visible: true }).allInnerTexts();
		// BUG PDV-06-1: команди «Зареєструвати вручну» у формі немає
		expect.soft(commands.some((c) => /Зареєструвати вручну/.test(c)), `BUG PDV-06-1: команди форми: ${commands.join(", ")}`).toBe(true);
	});
});

const REGISTER = "Tax Invoice Register";
const period = () => ({ date_from: `${V.today().slice(0, 7)}-01`, date_to: `${V.today().slice(0, 7)}-28` });

test("PDV-07 Реєстр ПН і регістри зобов'язань/кредиту", async ({ page, desk, api, admin, tag }) => {
	// BUG PDV-07-1: звіт «Реєстр ПН» завжди порожній (є лише структура) — docs/тестування/дефекти/PDV-07-1.md
	test.fail(true, "BUG PDV-07-1");
	const w = await V.make_vat_world(api, admin, tag);
	const supplier = await make_supplier_with_tin(api, admin, w);
	const shipment_a = await V.ship(api, w, [{ qty: 2, price: 100 }]);
	const shipment_b = await V.ship(api, w, [{ qty: 1, price: 100 }]);
	const invoice_a = await V.make_tax_invoice(api, w, "Sales Shipment", shipment_a.name, { registered: true });
	const invoice_b = await V.make_tax_invoice(api, w, "Sales Shipment", shipment_b.name);
	const correction = await adjust(api, w, invoice_a, { qty_before: 2, price_before: 100, qty_after: 1, price_after: 100, base_document: shipment_a.name });
	const incoming = await api.submit(incoming_doc(w, supplier, { supplier_invoice_date: V.today(), erpn_reg_date: V.today() }));

	await test.step("регістр зобов'язань: ПН A зареєстрована, ПН B ні, РК — зі знаком мінус; період — місяць документа", async () => {
		const rows = await api.list("VAT Liabilities", { filters: { organization: w.org.name }, fields: ["tax_document", "base", "vat_amount", "registered", "tax_period", "invoice_number"], order_by: "creation asc" });
		const by = Object.fromEntries(rows.map((x) => [x.tax_document, x]));
		expect([by[invoice_a.name].base, by[invoice_a.name].vat_amount, by[invoice_a.name].registered]).toEqual([200, 40, 1]);
		expect([by[invoice_b.name].base, by[invoice_b.name].vat_amount, by[invoice_b.name].registered]).toEqual([100, 20, 0]);
		expect([by[correction.name].base, by[correction.name].vat_amount, by[correction.name].registered]).toEqual([-100, -20, 0]);
		expect(rows.every((x) => x.tax_period.slice(0, 7) === V.today().slice(0, 7))).toBe(true);
		expect(await V.reg_sum(api, "VAT Liabilities", { organization: w.org.name }, "vat_amount"), "ПН A + ПН B + РК: 40 + 20 − 20").toBe(40);
	});
	await test.step("регістр кредиту: вхідна ПН — повний кредит у місяці реєстрації", async () => {
		const rows = await V.reg(api, "VAT Credit", incoming.name);
		expect(rows.map((x) => [x.tax_period.slice(0, 7), x.base, x.credit_vat, x.non_credit_vat])).toEqual([[V.today().slice(0, 7), 500, 100, 0]]);
	});
	await test.step("звіт «Реєстр ПН»: видані ПН і РК, отримана ПН; статуси, номери ЄРПН, ПДВ збігаються з регістрами", async () => {
		await desk.open();
		const rows = await desk.report(REGISTER, { organization: w.org.name, ...period() });
		const by = Object.fromEntries(rows.filter((x) => x.document).map((x) => [x.document, x]));
		// BUG PDV-07-1: звіт повертає порожній перелік
		expect.soft(Object.keys(by).sort(), "BUG PDV-07-1: документи звіту «Реєстр ПН»").toEqual([invoice_a.name, invoice_b.name, correction.name, incoming.name].sort());
		expect.soft(by[invoice_a.name]?.erpn_status, "BUG PDV-07-1: статус ПН A").toBe("registered");
		expect.soft(by[invoice_a.name]?.erpn_reg_number, "BUG PDV-07-1: номер ЄРПН ПН A").toBe(invoice_a.erpn_reg_number);
		expect.soft(by[invoice_b.name]?.erpn_status, "BUG PDV-07-1: статус ПН B").toBe("not_registered");
		const issued = rows.filter((x) => [invoice_a.name, invoice_b.name, correction.name].includes(x.document)).reduce((s, x) => s + x.vat_amount, 0);
		expect.soft(issued, "BUG PDV-07-1: Σ ПДВ виданих = обороти регістра зобов'язань (40)").toBe(40);
	});
});

test.describe("PDV-08", () => {
	// intermediate refreshes of the report while the filters are being set give server messages about the missing ones
	test.use({ ignore_console: [/Не вказано організацію|Номер місяця має бути|Рік має бути/] });

	test("PDV-08 Декларація з ПДВ: рядки заповнюються з регістрів", async ({ page, desk, api, admin, tag }) => {
		// BUG PDV-08-1: рядок 13 «Податковий кредит» завжди 0: відбір `erpn_reg_number not in ["", None]` не повертає рядків — docs/тестування/дефекти/PDV-08-1.md
		test.fail(true, "BUG PDV-08-1");
		const w = await V.make_vat_world(api, admin, tag);
		const supplier = await make_supplier_with_tin(api, admin, w);
		const shipment_a = await V.ship(api, w, [{ qty: 2, price: 100 }]);
		const shipment_b = await V.ship(api, w, [{ qty: 1, price: 100 }]);
		const invoice_a = await V.make_tax_invoice(api, w, "Sales Shipment", shipment_a.name, { registered: true });
		await V.make_tax_invoice(api, w, "Sales Shipment", shipment_b.name);
		// РК-1 (повернення 1 шт) не зареєстрований: у розділі І не враховується (docs/звітність/декларація-пдв.md, рядок 10.1); РК-2 (ціна 100 → 90) зареєстрований
		await adjust(api, w, invoice_a, { qty_before: 2, price_before: 100, qty_after: 1, price_after: 100, base_document: shipment_a.name });
		await adjust(api, w, invoice_a, { reason: "price_change", qty_before: 1, price_before: 100, qty_after: 1, price_after: 90, base_document: shipment_a.name, registered: true });
		await api.submit(incoming_doc(w, supplier, { supplier_invoice_date: V.today(), erpn_reg_date: V.today() }));
		const [year, month] = V.today().split("-").map(Number);

		await desk.open();
		const rows = await desk.report("VAT Return", { organization: w.org.name, periodicity: "month", year, period_number: month, report_type: "original" });
		const line = (code) => rows.find((x) => x.line === code);
		await test.step("розділ І: база й ПДВ 20 % з регістра зобов'язань: ПН (в т. ч. незареєстрована) і зареєстрований РК", async () => {
			expect(line("1").base, "200 + 100 − 10").toBe(290);
			expect(line("6.1").vat_amount, "40 + 20 − 2").toBe(58);
			expect(line("10.1").vat_amount, "усього зобов'язань").toBe(58);
		});
		await test.step("розділ ІІ: податковий кредит за зареєстрованою вхідною ПН (регістр кредиту)", async () => {
			const credit = await V.reg_sum(api, "VAT Credit", { organization: w.org.name }, "credit_vat");
			expect(credit, "у регістрі кредиту — 100").toBe(100);
			expect.soft(line("13").vat_amount, "BUG PDV-08-1: рядок 13 = Σ credit_vat регістра").toBe(100);
			expect.soft(line("16").vat_amount, "BUG PDV-08-1: всього кредиту = 13 ± 15").toBe(100);
		});
		await test.step("розділ ІІІ: до сплати / від'ємне значення", async () => {
			expect.soft(line("17").vat_amount, "BUG PDV-08-1: до сплати = max(10.1 − 16, 0)").toBe(0);
			expect.soft(line("18").vat_amount, "BUG PDV-08-1: від'ємне значення = max(16 − 10.1, 0)").toBe(42);
			expect(line("19").vat_amount).toBe(0);
			expect.soft(line("20").vat_amount, "BUG PDV-08-1: до сплати після врахування залишку").toBe(0);
		});
	});
});
