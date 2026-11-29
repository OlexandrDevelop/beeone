// Розділ 14 «Інші підсистеми» docs/тестування/сценарії-e2e.md (ROZ-02…ROZ-04) і специфікація tasks/роздріб/ROZ-305-rmk-shift-commands.md (e2e РМК).
// Очікування — з docs/роздріб (робоче-місце-касира.md «Режим касира», «Команди (кнопки)», «Кроки алгоритму»;
// журнал-дій-каси.md «Події», «Перегляд»; зміна.md А1–А3). Фіскальний пристрій — емулятор, сайт — пул-стек (не живий сайт).
// Дані — через API з унікальним tag; усе, що робить касир, — у браузері.
const { test, expect } = require("../lib/fixtures");
const { Api } = require("../lib/api");
const { ENV } = require("../lib/env");
const A = require("../lib/adm");
const D = require("../lib/data");
const M = require("../lib/money");

const PAGE = "hivefirm.retail.page.pos_workplace.pos_workplace.";

// the refusals the scenarios expect: the server of the cashier mode refuses the other methods (kiosk.blocked),
// «Копія чека» before the first receipt, «Відкрити скриньку» without the cash program
// (one regex: an array of several would be read by Playwright as [value, options] of the fixture)
test.use({ ignore_console: [/Доступно лише робоче місце касира|немає фіскалізованого чека|Грошова скринька не підключена/] });

// EAN-13 with the GS1 check digit; the prefix 48 is not a weighted one (20–29)
function ean13(seed) {
	const body = ("48" + String(seed).replace(/\D/g, "") + "0000000000").slice(0, 12);
	const sum = body.split("").reduce((s, d, i) => s + Number(d) * (i % 2 ? 3 : 1), 0);
	return body + ((10 - (sum % 10)) % 10);
}

// a cashier of the cashier mode with an own store, cash box (funded), price type, two items with barcodes and stock;
// the register is made by the automatic setup of the first entry (ROZ-302) and gets the emulator as its fiscal device
async function make_cash_desk(api, admin, tag) {
	const r = await D.refs(api);
	const m = await M.money_refs(api);
	const email = `pos305-${tag.toLowerCase()}@hivefirm.test`;
	await A.make_user(admin, email, ["Касир"]);
	const price_type = await admin.insert({ doctype: "Price Type", title: `Роздрібна ${tag}`, for_sale: 1, amount_includes_vat: 1, currency: "UAH" });
	const store = await api.insert({ doctype: "Business Unit", title: `Магазин ${tag}`, unit_type: "retail_store", retail_point_kind: "automated",
		retail_price_type: price_type.name });
	const cash_box = await M.make_cash_box(admin, tag);
	await M.fund_cash(api, m, cash_box.name, 1000);
	const defaults = { pos_only: 1, organization: r.organization, warehouse: store.name, cash_box: cash_box.name, sale_price_type: price_type.name };
	const existing = await admin.exists("User Default", { user: email });
	if (existing) await admin.update("User Default", existing, defaults);
	else await admin.insert({ doctype: "User Default", user: email, ...defaults });

	// a fresh site has no such rate: the same record as lib/other.js vat_zero
	const no_vat = (await api.exists("VAT Rate", { vat_kind: "not_object" }))
		|| (await admin.insert({ doctype: "VAT Rate", vat_code: "e2e0", vat_name: "Без ПДВ E2E", vat_kind: "not_object", rate: 0 })).name;
	const goods = [];
	for (const [i, price] of [[1, 30], [2, 45]]) {
		// «Не є об'єктом ПДВ»: a group every fiscal provider has (the default rate of a site may have none, e.g. 14 %)
		const item = await D.make_item(api, `${tag}-${i}`, { vat_rate: no_vat });
		const barcode = ean13(String(Math.floor(Math.random() * 1e9)).padStart(9, "0") + i);
		await admin.insert({ doctype: "Item Barcode", barcode, item: item.name, uom: r.uom });
		goods.push({ item, barcode, price });
	}
	// the prices of the register: a posted «Встановлення цін» from today
	const prices = await api.insert({
		doctype: "Price Setting", operation_kind: "own_prices", posting_date: D.today(), posting_time: "00:00:01",
		prices: goods.map((g) => ({ price_type: price_type.name, item: g.item.name, uom: r.uom, price: g.price })),
	});
	await api.call("frappe.client.submit", { doc: prices });
	const supplier = await D.make_supplier(api, tag);
	await D.post_purchase_receipt(api, tag, supplier, goods.map((g) => ({ item: g.item.name, qty: 10, price: 10 })), { warehouse: store.name });

	// the first entry of the cashier sets the register up (kiosk.autosetup); the fiscal device is the emulator
	const cashier = await new Api(ENV.url).login(email, A.PASSWORD);
	const register = (await cashier.call(PAGE + "get_state")).pos_register;
	const fiscal_number = String(Date.now()).slice(-9);
	const device = await admin.insert({ doctype: "Fiscal Device Setting", title: `ФП ${tag}`, organization: r.organization, provider: "emulator", fiscal_number });
	await admin.update("POS Register", register, { fiscal_device: device.name });
	return { email, cashier, register, goods, store };
}

// the keyboard «scanner»: the characters come faster than 50 ms and end with Enter (docs «Сканер штрихкоду»). A HID scanner
// types a whole code in a few milliseconds; the keys are dispatched in one call of the page, so the load of the test
// machine cannot stretch the intervals between them (the page listens to the keys on the document, wherever the focus is)
async function scan(page, code) {
	await expect(page.locator(".modal.show")).toHaveCount(0);
	await page.evaluate((text) => {
		const target = document.activeElement || document.body;
		for (const key of [...text, "Enter"]) target.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
	}, code);
}

const modal = (page) => page.locator(".modal.show").last();
async function fill(page, fieldname, value) {
	const input = modal(page).locator(`[data-fieldname="${fieldname}"] input`).first();
	await input.fill(String(value));
	await input.press("Tab");
}
async function more(page, key) {
	await expect(page.locator(".modal.show")).toHaveCount(0);
	await page.locator('[data-cmd="more"]').click();
	await expect(modal(page)).toContainText("Службове внесення");
	await modal(page).locator(`[data-k="${key}"]`).click();
}
const banner = (page) => page.locator(".hf-pos-banner");
// the primary button of the dialog by its label (a dialog of the platform has hidden primary buttons as well)
const primary = (page, label) => modal(page).getByRole("button", { name: label, exact: true }).click();

// every subsequence item appears in `list` in the given order
function in_order(list, wanted) {
	let i = 0;
	for (const event of list) if (event === wanted[i]) i++;
	return i === wanted.length ? [] : wanted.slice(i);
}

// the shift of the register left open by the scenario (also after a failure) is closed by its cashier with the Z-report
async function close_own_shift(desk) {
	if (!desk) return;
	const state = await desk.cashier.call(PAGE + "get_state", { pos_register: desk.register }).catch(() => null);
	if (!state || !state.shift || state.shift_state !== "open") return;
	const { expected_cash } = await desk.cashier.call(PAGE + "expected_cash", { shift: state.shift });
	await desk.cashier.call(PAGE + "close_shift", { shift: state.shift, counted_cash: expected_cash });
}

// «Роздріб» back as it was; the server refuses to turn it off while any shift of the site is open (other scenarios
// may hold one): then it stays on
async function restore_retail(admin, settings) {
	if (settings.use_retail) return;
	if ((await admin.list("POS Shift", { filters: { shift_state: "open" }, limit: 1 })).length) return;
	await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_retail: 0 });
}

test("ROZ-02 РМК: вхід у режимі касира, зміна, скан двох товарів, оплата з рештою, повернення, внесення, X, закриття, журнал сеансу", async ({ page, api, admin, tag }) => {
	test.setTimeout(240000);
	const settings = await admin.get_doc("HiveFirm Settings", "HiveFirm Settings");
	if (!settings.use_retail) await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_retail: 1 });
	let desk;
	try {
		desk = await make_cash_desk(api, admin, tag);
		const [first, second] = desk.goods;

		// вхід користувача з pos_only → лише РМК на весь екран без оболонки
		await A.login_as(page, desk.email);
		await page.goto("/app");
		await expect(page).toHaveURL(/\/pos-workplace/);
		await expect(page.locator(".hf-pos-screen")).toBeVisible();
		await expect(page.locator("body")).toHaveClass(/hf-kiosk/);
		await expect(page.locator(".navbar").first()).toBeHidden();

		// сервер відхиляє інші методи (спроба відкрити список у браузері — окремий тест нижче)
		const refused = await A.attempt(() => desk.cashier.call("frappe.client.get_list", { doctype: "Item" }));
		expect(refused.ok).toBe(false);
		expect(refused.text).toContain("Доступно лише робоче місце касира");

		// відкрити зміну
		await page.locator(".hf-pos-open").click();
		await expect(banner(page)).toContainText("Зміну відкрито");
		await expect(page.locator(".hf-pos-scan")).toBeVisible();
		const shift = (await admin.list("POS Shift", { filters: { pos_register: desk.register, shift_state: "open" }, fields: ["name"] }))[0].name;

		// два товари клавіатурним «сканером»
		await scan(page, first.barcode);
		await expect(page.locator(".hf-pos-cart tr[data-idx]")).toHaveCount(1);
		await scan(page, second.barcode);
		await expect(page.locator(".hf-pos-cart tr[data-idx]")).toHaveCount(2);
		await expect(page.locator(".hf-pos-total")).toContainText("75,00");

		// оплата готівкою з рештою: отримано 100 → решта 25
		await page.locator('[data-cmd="pay"]').click();
		const pay = page.locator(".hf-pos-paydialog.show");
		await pay.locator(".hf-pos-received").fill("100");
		await expect(pay.locator(".hf-pos-change")).toContainText("25,00");
		await pay.locator(".hf-pos-go").click();
		await expect(banner(page)).toContainText("пробито");
		await expect(banner(page)).toContainText("решта 25,00");
		await expect(page.locator(".hf-pos-cart tr[data-idx]")).toHaveCount(0);
		const [sale] = await admin.list("POS Receipt", { filters: { shift, docstatus: 1 }, fields: ["name", "fiscal_code", "receipt_status", "change", "cash_received"] });
		expect([sale.receipt_status, sale.cash_received, sale.change]).toEqual(["fiscalized", 100, 25]);

		// повернення: пошук чека за фіскальним номером, один рядок, причина
		await page.locator('[data-cmd="refund"]').click();
		await fill(page, "q", sale.fiscal_code);
		await primary(page, "Знайти чек");
		await expect(modal(page)).toContainText("Що повертаємо");
		const first_row = (await api.get_doc("POS Receipt", sale.name)).inventory.find((x) => x.item === first.item.name);
		await fill(page, "q" + first_row.idx, 1);
		await fill(page, "reason", "брак");
		await primary(page, "Повернути");
		await expect(banner(page)).toContainText("Повернення");
		const [ret] = await admin.list("POS Return", { filters: { receipt: sale.name }, fields: ["name", "docstatus", "receipt_status", "document_amount"] });
		expect([ret.docstatus, ret.receipt_status, ret.document_amount]).toEqual([1, "fiscalized", 30]);

		// службове внесення
		await more(page, "in");
		await fill(page, "amount", 200);
		await fill(page, "purpose", "розмін");
		await primary(page, "Внести");
		await expect(banner(page)).toContainText("Внесено");

		// X-звіт: продаж 75, повернення 30, внесення 200, готівки 245; зміна відкрита
		await more(page, "x");
		const x = page.locator(".hf-pos-xreport");
		await expect(x).toContainText("75,00");
		await expect(x).toContainText("245,00");
		// Esc — закрити діалог (таблиця «Клавіші»)
		await page.keyboard.press("Escape");
		await expect(x).toBeHidden();
		expect((await api.get_doc("POS Shift", shift)).shift_state).toBe("open");

		// закриття зміни з фактичною готівкою (на 5 менше) → розбіжність, Z-звіт
		await more(page, "close");
		await expect(modal(page)).toContainText("245,00");
		await fill(page, "counted", 240);
		await primary(page, "Закрити зміну (Z-звіт)");
		await expect(banner(page)).toContainText("Зміну закрито");
		await expect(banner(page)).toContainText("розбіжність готівки");
		const closed = await api.get_doc("POS Shift", shift);
		expect([closed.shift_state, closed.counted_cash, closed.cash_difference]).toEqual(["closed", 240, -5]);
		await expect(page.locator(".hf-pos-open")).toBeVisible();

		// the number of the session of the page: the server events of the shift carry it
		const [opened] = await admin.list("POS Event Log", { filters: { event: "shift.open", shift }, fields: ["session_id"] });
		const session = opened.session_id;
		expect(session).toMatch(/^[0-9a-f-]{36}$/);

		// «Вийти» → сторінка входу, подія kiosk.logout
		await page.locator(".hf-pos-exit").click();
		await expect(modal(page)).toContainText("Вийти з робочого місця касира?");
		await primary(page, "Так");
		await expect(page).toHaveURL(/\/login|\/$/);

		// журнал містить усі події сеансу по порядку
		await expect
			.poll(async () => (await admin.list("POS Event Log", { filters: { session_id: session, event: "kiosk.logout" } })).length, { timeout: 15000 })
			.toBe(1);
		await expect
			.poll(async () => (await admin.list("POS Event Log", { filters: { session_id: session, event: "refund.pick" } })).length, { timeout: 15000 })
			.toBe(1);
		const rows = await admin.list("POS Event Log", { filters: { session_id: session }, fields: ["event", "seq", "source", "server_time", "client_time"], order_by: "server_time asc" });
		const page_events = rows.filter((e) => e.source === "page").sort((a, b) => a.seq - b.seq).map((e) => e.event);
		const server_events = rows.filter((e) => e.source === "server").map((e) => e.event);
		expect(in_order(page_events, ["session.open", "scan.input", "scan.input", "pay.open", "pay.amount", "refund.pick"]), page_events.join(", ")).toEqual([]);
		expect(in_order(server_events, ["shift.open", "scan.found", "cart.add", "scan.found", "cart.add", "pay.confirm", "fiscal.response", "doc.post",
			"refund.find", "refund.confirm", "shift.cash_in", "shift.x_report", "shift.close", "kiosk.logout"]), server_events.join(", ")).toEqual([]);
	} finally {
		await close_own_shift(desk);
		await restore_retail(admin, settings);
	}
});

test("ROZ-03 РМК: копія чека, скринька, діагностика з номером сеансу", async ({ page, api, admin, tag }) => {
	test.setTimeout(180000);
	const settings = await admin.get_doc("HiveFirm Settings", "HiveFirm Settings");
	if (!settings.use_retail) await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_retail: 1 });
	let desk;
	try {
		desk = await make_cash_desk(api, admin, tag);
		await A.login_as(page, desk.email);
		await page.goto("/app/pos-workplace");
		await page.locator(".hf-pos-open").click();
		await expect(page.locator(".hf-pos-scan")).toBeVisible();

		// копія чека: до першого чека — відмова; після — повторний друк останнього чека зміни
		await more(page, "copy");
		await expect(banner(page)).toContainText("немає фіскалізованого чека");
		await scan(page, desk.goods[0].barcode);
		await expect(page.locator(".hf-pos-cart tr[data-idx]")).toHaveCount(1);
		await page.keyboard.press("F3");
		await expect(banner(page)).toContainText("пробито");
		const popup = page.waitForEvent("popup");
		await more(page, "copy");
		const print = await popup;
		expect(print.url()).toContain("format=pos_receipt_copy");
		await print.close();

		// скринька: без програми каси — зрозуміла відмова
		await more(page, "drawer");
		await expect(banner(page)).toContainText("Грошова скринька не підключена");

		// «Надіслати діагностику» → «Діагностику надіслано, номер {сеанс}», подія agent.diagnostics цього сеансу
		await more(page, "diag");
		const text = await page.locator(".hf-pos-diag").innerText();
		const session = (text.match(/[0-9a-f-]{36}/) || [])[0];
		expect(text).toContain("Діагностику надіслано, номер");
		expect(session).toBeTruthy();
		const [diag] = await admin.list("POS Event Log", { filters: { session_id: session, event: "agent.diagnostics" }, fields: ["data", "pos_register"] });
		expect(diag.pos_register).toBe(desk.register);
		const data = typeof diag.data === "string" ? JSON.parse(diag.data) : diag.data;
		expect(data.page.route).toBe("pos-workplace");
		await expect
			.poll(async () => (await admin.list("POS Event Log", { filters: { session_id: session, event: ["in", ["receipt.copy", "agent.drawer"]] } })).length, { timeout: 15000 })
			.toBe(2);
	} finally {
		await close_own_shift(desk);
		await restore_retail(admin, settings);
	}
});

test("ROZ-04 Режим касира: спроба відкрити список → назад на РМК", async ({ page, api, admin, tag }) => {
	test.setTimeout(180000);
	const settings = await admin.get_doc("HiveFirm Settings", "HiveFirm Settings");
	if (!settings.use_retail) await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_retail: 1 });
	let desk;
	try {
		desk = await make_cash_desk(api, admin, tag);
		await A.login_as(page, desk.email);
		await page.goto("/app");
		await expect(page.locator(".hf-pos-screen")).toBeVisible();
		// переходом усередині сторінки і адресою в рядку браузера: щоразу РМК, без вікон, адреса РМК
		for (const go of [() => page.evaluate(() => frappe.set_route("List", "Item")), () => page.goto("/app/item")]) {
			await go();
			await expect(page.locator(".hf-pos-screen")).toBeVisible();
			await expect(page.locator(".frappe-list")).toHaveCount(0);
			await page.waitForTimeout(1000);
			// ROZ-04-1 (fixed): без вікна «Немає доступу», адреса — РМК
			await expect(page.locator(".modal.show")).toHaveCount(0);
			await expect(page).toHaveURL(/\/pos-workplace$/);
		}
		await expect
			.poll(async () => (await admin.list("POS Event Log", { filters: { event: "kiosk.blocked", user: desk.email } })).length)
			.toBeGreaterThan(0);
	} finally {
		await close_own_shift(desk);
		await restore_retail(admin, settings);
	}
});
