// «Нефункціональні» docs/тестування/сценарії-e2e.md (NF-01…NF-03): візуальна регресія, швидкодія, темна тема.
// Очікування — з doc сценаріїв: еталон скриншотів, пороги швидкодії (список документів і форма — до 2 с, звіт за рік — до 5 с), читабельність
// основних форм у темній темі.
const { test, expect } = require("../lib/fixtures");
const { today } = require("../lib/data");
const A = require("../lib/adm");

// ---------------------------------------------------------------- NF-01

// Еталонні скриншоти — dev/e2e/baselines/*.png (скриншот елемента, образ Playwright один і той самий, тож без суфікса платформи).
// Порівняння: maxDiffPixelRatio 2 % (playwright.config.js). Мінливе (дата, час, рядки списку) закрите маскою.
// Оновити еталони (навмисна зміна вигляду): dev/e2e/run.sh update-baselines — і переглянути зміни PNG у git diff.
test.describe("NF-01", () => {
test("NF-01 Візуальна регресія: меню, список, форми контрагента й замовлення порівнюються з еталоном", async ({ page, desk }) => {
	await desk.open();
	// the volatile: date, time, the rows and the counters of a list
	const volatile = (win) => [win.locator("input[data-fieldtype='Date'], input[data-fieldtype='Time'], input[data-fieldtype='Datetime'], .bf-dt input, .list-count, .frappe-list .result").filter({ visible: true })];
	const shot = async (name, target, mask = []) => {
		await page.waitForTimeout(500); // the window finishes its animation
		await expect(target, name).toHaveScreenshot(`${name}.png`, { mask });
	};

	await test.step("меню розділу «Продажі та CRM»", async () => {
		await desk.open_section("sales");
		await shot("menu-sales", page.locator("#bo-panel"));
		await page.keyboard.press("Escape");
		await desk.close_all();
	});
	await test.step("список «Контрагенти» (рядки закриті маскою)", async () => {
		await desk.open_list("Counterparty");
		await shot("list-counterparty", desk.active(), (await volatile(desk.active())).flat());
		await desk.close_all();
	});
	await test.step("нова форма контрагента", async () => {
		await desk.new_doc("Counterparty");
		const form = desk.active();
		await expect(form.locator('.bf-bar button').filter({ hasText: /^Записати і закрити$/ })).toHaveCount(1);
		await expect(form.locator('.bf-main > .bf-tabs [role="tab"]')).toHaveText(["Основне", "Договори", "Контактні особи", "Банківські рахунки", "Додатково"]);
		await shot("form-counterparty", desk.active(), (await volatile(desk.active())).flat());
		await desk.close_all();
	});
	await test.step("нова форма замовлення покупця", async () => {
		await desk.new_doc("Customer Order");
		const form = desk.active();
		await expect(form.locator('.bf-main > .bf-tabs [role="tab"]')).toHaveText(["Товари, послуги", "Оплата", "Додатково"]);
		for (const field of ["posting_date", "counterparty", "contract", "order_state"]) {
			await expect(form.locator(`.bf-header > .bf-grid > [data-fieldname="${field}"]`)).toBeVisible();
		}
		await form.locator('.bf-main > .bf-tabs [data-grp="payment"]').click();
		await expect(form.locator('[data-fieldname="payment_calendar"]')).toBeVisible();
		await form.locator('.bf-main > .bf-tabs [data-grp="goods"]').click();
		await expect(form.locator('[data-fieldname="inventory"]')).toBeVisible();
		await shot("form-customer-order", desk.active(), (await volatile(desk.active())).flat());
		await desk.close_all();
	});
});
});

// ---------------------------------------------------------------- NF-02

// Обсяг. У doc — список документів на 19 тис. На пул-стеку документів немає: сценарій дозорює їх сам (зберігаються між запусками,
// наступний запуск лише доповнює до потрібного числа). Створення йде через API пачками по 100 документів, по 4 пачки одночасно
// (≈ 20 документів за секунду на пул-стеку): 3 000 чернеток замовлень — близько двох хвилин, 19 000 — 15-20 хвилин,
// тому типовий обсяг менший; повний обсяг з doc — E2E_NF_ORDERS=19000 (і E2E_NF_POSTED=… для звіту). Пороги ті самі, що в doc.
const ORDERS = +(process.env.E2E_NF_ORDERS || 3000);
const POSTED = +(process.env.E2E_NF_POSTED || 150);
const LIST_FORM_MS = 2000;
const REPORT_MS = 5000;

// the time from the user's action to the shown result; the median of the runs (the first run of a page also loads its scripts)
const median = (xs) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)];

test.describe("NF-02", () => {
test.setTimeout(30 * 60 * 1000);

test("NF-02 Швидкодія: відкриття списку документів і форми — до 2 с, звіт за рік — до 5 с", async ({ page, desk, api }, info) => {
	const volume = await test.step(`обсяг: ${ORDERS} замовлень покупців (чернетки) і ${POSTED} проведених надходжень`, () => A.ensure_volume(api, { orders: ORDERS, posted: POSTED }));
	await info.attach("volume.json", { body: JSON.stringify({ requested: { orders: ORDERS, posted: POSTED }, on_site: volume }, null, 1), contentType: "application/json" });
	expect(volume.orders, "документів на сайті не менше, ніж запитано").toBeGreaterThanOrEqual(ORDERS);

	await desk.open();
	const results = {};
	const measure = async (label, limit, run, times = 3) => {
		const ms = [];
		for (let i = 0; i < times; i++) {
			await desk.close_all();
			ms.push(await run());
		}
		results[label] = { ms, median: median(ms), limit };
		expect.soft(median(ms), `${label}: ${ms.join(" / ")} мс (поріг ${limit} мс)`).toBeLessThanOrEqual(limit);
	};
	const ready_list = (page) => page.waitForFunction(() => document.querySelector(".bo-win.is-active .frappe-list .list-row-container") && !document.querySelector(".bo-win.is-active .bo-win-loader"), null, { polling: "raf", timeout: 60000 });

	await test.step("список документів: відкриття до 2 с", async () => {
		await measure("список «Замовлення покупця»", LIST_FORM_MS, async () => {
			await desk.forget_list_filters("Customer Order");
			const t0 = Date.now();
			await page.evaluate(() => beeone.shell.open(["List", "Customer Order", "List"]));
			await ready_list(page);
			return Date.now() - t0;
		});
	});

	await test.step("форма документа: відкриття до 2 с", async () => {
		const [order] = await api.list("Customer Order", { filters: { counterparty: volume.cp }, limit: 1, order_by: "creation asc" });
		await measure("форма «Замовлення покупця»", LIST_FORM_MS, async () => {
			const t0 = Date.now();
			await page.evaluate((n) => beeone.shell.open(["Form", "Customer Order", n]), order.name);
			await page.waitForFunction(() => document.querySelector(".bo-win.is-active .form-layout") && !document.querySelector(".bo-win.is-active .bo-win-loader") && window.cur_frm && !cur_frm.is_new(), null, { polling: "raf", timeout: 60000 });
			return Date.now() - t0;
		});
	});

	await test.step("звіти за рік: формування до 5 с", async () => {
		const year = today().slice(0, 4);
		for (const [name, filters] of [
			["Stock Balance Report", { date_from: `${year}-01-01`, date_to: `${year}-12-31` }],
			["Sales Report", { date_from: `${year}-01-01`, date_to: `${year}-12-31` }],
			["Gross Profit Report", { date_from: `${year}-01-01`, date_to: `${year}-12-31` }],
		]) {
			await measure(`звіт «${name}» за ${year} рік`, REPORT_MS, async () => {
				await page.evaluate((f) => (frappe.route_options = { ...f }), filters);
				const t0 = Date.now();
				await page.evaluate((n) => beeone.shell.open(["query-report", n]), name);
				await page.waitForFunction((n) => frappe.query_report && frappe.query_report.report_name === n && frappe.query_report.filters && frappe.query_report.filters.length && !frappe.query_report.is_loading && (frappe.query_report.datatable || document.querySelector(".bo-win.is-active .msg-box")), name, { polling: "raf", timeout: 60000 });
				return Date.now() - t0;
			}, 3);
		}
	});

	await info.attach("timings.json", { body: JSON.stringify(results, null, 1), contentType: "application/json" });
	console.log("NF-02 timings:", JSON.stringify(results));
});
});

// ---------------------------------------------------------------- NF-03

test.describe("NF-03", () => {
test("NF-03 Темна тема: основні форми, список, звіт і меню читабельні (контраст тексту, немає світлих плям)", async ({ page, desk, api, admin, tag }, info) => {
	const { make_counterparty, make_customer_order } = require("../lib/data");
	const S = require("../lib/sales");
	const { order } = await make_customer_order(api, tag, { qty: 2, price: 100 });
	const email = "e2e@beeone_app.test";
	const theme = (await admin.get_doc("User", email)).desk_theme;
	const views = {};
	// the measure of a view and its screenshot (the evidence of the report)
	const look = async (label, selector) => {
		views[label] = await A.contrast_report(page, { selector });
		await info.attach(`dark ${label}`, { body: await page.screenshot(), contentType: "image/png" });
	};
	try {
		await admin.update("User", email, { desk_theme: "Dark" });
		await desk.open();
		expect(await page.evaluate(() => document.documentElement.getAttribute("data-theme")), "тема застосована").toBe("dark");

		await test.step("меню розділу", async () => {
			await desk.open_section("sales");
			await look("меню «Продажі та CRM»", "#bo-panel");
			await page.keyboard.press("Escape");
		});
		await test.step("список контрагентів", async () => {
			await desk.open_list("Counterparty");
			await look("список «Контрагенти»", ".bo-win.is-active");
		});
		await test.step("нова форма контрагента", async () => {
			await desk.new_form("Counterparty");
			await look("форма «Контрагент»", ".bo-win.is-active");
		});
		await test.step("форма замовлення покупця з таблицями", async () => {
			await desk.open_form("Customer Order", order.name);
			await look("форма «Замовлення покупця»", ".bo-win.is-active");
		});
		await test.step("звіт", async () => {
			await S.report(desk, "Stock Balance Report", { date_from: `${today().slice(0, 4)}-01-01`, date_to: today() });
			await look("звіт «Запаси на складах»", ".bo-win.is-active");
		});
	} finally {
		await admin.update("User", email, { desk_theme: theme || "Light" });
	}
	await info.attach("contrast.json", { body: JSON.stringify(views, null, 1), contentType: "application/json" });
	for (const [view, r] of Object.entries(views)) {
		const check = expect;
		check(r.low.slice(0, 8), `${view}: текст із контрастом нижче 3:1 (${r.low.length})`).toEqual([]);
		check(r.patches.slice(0, 5), `${view}: світлі плями у темній темі (${r.patches.length})`).toEqual([]);
	}
});
});
