// Розділ 13 «Звітність до ДПС» docs/тестування/сценарії-e2e.md (ZVT-01…ZVT-06).
// Очікування — з docs/звітність (звіт-календар-звітності.md, декларація-єп-фоп.md, декларація-єп-юрособи.md, декларація-прибуток.md,
// звіт-пдфо-вз-есв.md, подання-звітності.md, журнал-поданих-звітів.md, книга-обліку-доходів.md, книга-обліку-доходів-і-витрат.md).
// Дані — через API (lib/vat.js); звіти й сторінки відкриваються в браузері. Справжнього подання в ДПС і тестового ЦСК ІІТ у середовищі немає.
const { test, expect } = require("../lib/fixtures");
const V = require("../lib/vat");
const M = require("../lib/money");
const D = require("../lib/data");

// звіти без реалізації на сервері дають помилку виконання: вона очікувана в консолі браузера
test.use({ ignore_console: [/has no attribute 'execute'|Не вказано організацію|Номер місяця/] });

const round2 = (v) => Math.round((v + Number.EPSILON) * 100) / 100;
const book = (api, org) => api.list("Tax Book Entry", { filters: { organization: org }, fields: ["entry_kind", "amount", "entry_date", "source_document", "line_no"], order_by: "entry_date asc" });

// граничний строк: кінець періоду + 20 днів, з перенесенням на понеділок, якщо вихідний (ЦКУ ст. 254)
function deadline(year, month) {
	const d = new Date(Date.UTC(year, month, 20));
	while ([0, 6].includes(d.getUTCDay())) d.setUTCDate(d.getUTCDate() + 1);
	return d.toISOString().slice(0, 10);
}

test("ZVT-01 Календар звітності: звіти організації за матрицею зі строками", async ({ desk, api, admin, tag }) => {
	// BUG ZVT-01-1: звіт «Календар звітності» не має виконання (лише структура) — docs/тестування/дефекти/ZVT-01-1.md
	test.fail(true, "BUG ZVT-01-1");
	const w = await V.make_vat_world(api, admin, tag, { stock: 0 });
	const [year, month] = V.today().split("-").map(Number);
	await desk.open();
	const rows = await V.report_or_empty(desk, "Reporting Calendar", {
		organizations: JSON.stringify([w.org.name]), date_from: `${year}-${String(month).padStart(2, "0")}-01`, date_to: `${year}-12-31`, kind: "Reports", pending_only: 0,
	});
	// ТОВ на загальній системі з ПДВ (Ю2): декларація з ПДВ щомісяця, строк — 20 днів після місяця
	const vat = rows.find((r) => /ПДВ|vat/i.test(r.item || "") && r.deadline === deadline(year, month));
	expect.soft(!!vat, `BUG ZVT-01-1: рядок декларації з ПДВ за ${month}.${year} зі строком ${deadline(year, month)} (рядків у звіті: ${rows.length})`).toBe(true);
	expect.soft(rows.every((r) => r.organization === w.org.name)).toBe(true);
});

test("ZVT-02 Декларація ЄП ФОП / юрособи: дохід з книги, ставка, сума ЄП", async ({ desk, api, admin, tag }) => {
	// BUG ZVT-02-1: звіти «Декларація ЄП ФОП» і «Декларація ЄП юрособи» не мають виконання — docs/тестування/дефекти/ZVT-02-1.md
	test.fail(true, "BUG ZVT-02-1");
	const fop = await V.make_fop(api, admin, tag, { receipts: [{ amount: 1200, date: "2026-02-10" }, { amount: 600, date: "2026-05-10" }] });
	const entries = await book(admin, fop.org.name);
	const income = (to) => round2(entries.filter((e) => e.entry_kind === "income" && e.entry_date <= to).reduce((s, e) => s + e.amount, 0));
	expect(entries.length, "книга обліку доходів ФОП наповнена оплатами").toBe(2);
	await desk.open();
	// ФОП, 3 група, ІІ квартал, наростаючим підсумком: рядок 4 — дохід з початку року, 5 — до кварталу, 6 = 4 − 5, 8 = 6 × ставка
	const rows = await V.report_or_empty(desk, "EP FOP Return", { organization: fop.org.name, year: 2026, period_number: 2, report_type: "original" });
	const line = (n) => rows.find((r) => String(r.line) === String(n));
	expect.soft(line(4)?.amount ?? line(4)?.value, "BUG ZVT-02-1: рядок 4 — дохід нарост.").toBe(income("2026-06-30"));
	expect.soft(line(6)?.amount ?? line(6)?.value, "BUG ZVT-02-1: рядок 6 — дохід за квартал").toBe(round2(income("2026-06-30") - income("2026-03-31")));
	const llc = await V.make_vat_world(api, admin, `${tag}-Ю`, { stock: 0 });
	const llc_rows = await V.report_or_empty(desk, "EP LLC Return", { organization: llc.org.name, year: 2026, period_number: 2, report_type: "original" });
	expect.soft(llc_rows.length, "BUG ZVT-02-1: декларація ЄП юрособи — є рядки форми").toBeGreaterThan(0);
});

test("ZVT-03 Декларація з прибутку: рядки форми, строк подання", async ({ desk, api, admin, tag }) => {
	// BUG ZVT-03-1: звіт «Декларація з податку на прибуток» не має виконання — docs/тестування/дефекти/ZVT-03-1.md
	const w = await V.make_vat_world(api, admin, tag, { stock: 5 });
	// The profit-return contract requires an enabled general ledger.
	await admin.insert({ doctype: "Ledger Policy", organization: w.org.name, period: "2026-01-01", ledger_enabled: 1, statement_form: "small", result_closing_period: "month" });
	// Profit tax is a common statutory parameter; organization overrides are forbidden.
	const rates = await admin.list("Tax Parameter", { filters: { parameter: "profit_tax_rate", organization: ["is", "not set"], valid_from: ["<=", "2026-12-31"] }, fields: ["value"], order_by: "valid_from desc", limit: 1 });
	expect(Number(rates[0]?.value), "2026 statutory profit tax rate from the register").toBe(18);
	await V.ship(api, w, [{ qty: 2, price: 100 }]);
	await desk.open();
	const rows = await V.report_or_empty(desk, "Profit Tax Return", { organization: w.org.name, year: 2026, period_number: 4, report_type: "original" });
	expect.soft(rows.length, "BUG ZVT-03-1: рядки декларації з прибутку").toBeGreaterThan(0);
	const amount = (line) => Number(rows.find((row) => row.line === line)?.amount);
	// ВН-4 / A6: two units at the seeded stock cost 40 give ledger cost 80.
	expect([amount("01"), amount("05"), amount("09"), amount("12"), amount("13"), amount("17")]).toEqual([200, 80, 120, 120, 21.6, 21.6]);
});

test("ZVT-04 Звіт ПДФО/ВЗ/ЄСВ: нарахування, утримання, база ЄСВ за особою", async ({ desk, api, admin, tag }) => {
	// BUG ZVT-04-1: нарахування зарплати не проводиться на PostgreSQL (GroupingError) — docs/тестування/дефекти/ZVT-04-1.md
	// BUG ZVT-04-2: звіт «Податковий розрахунок» заповнює лише дивіденди (код 109), не зарплату (код 101) — docs/тестування/дефекти/ZVT-04-2.md
	const w = await V.make_vat_world(api, admin, tag, { stock: 0 });
	const employee = await M.make_employee(admin, tag, { organization: w.org.name });
	const position = (await api.list("Position", { limit: 1 }))[0]?.name || (await admin.insert({ doctype: "Position", code: tag.slice(-8), title: "Менеджер E2E" })).name;
	const schedule = (await api.list("Work Schedule", { limit: 1 }))[0]?.name;
	await admin.insert({ doctype: "Hire Transfer Dismissal", operation_kind: "hire", organization: w.org.name, posting_date: "2026-01-01", employees: [{ employee: employee.name, effective_date: "2026-01-01", department: w.r.department, position, work_schedule: schedule, salary_amount: 10000, employment_type: "main" }] }).then((h) => api.call("run_doc_method", { method: "submit", dt: "Hire Transfer Dismissal", dn: h.name }));
	const item = await api.exists("Income Expense Item", { predefined_id: "payroll" });
	const base = { department: w.r.department, business_line: w.business_line, income_expense_item: item };
	const accrual = {
		doctype: "Payroll Accrual", organization: w.org.name, pay_period: "2026-08-01", posting_date: "2026-08-31",
		accruals: [{ employee: employee.name, earning_kind: "salary", amount: 10000, ...base }],
		deductions: [{ employee: employee.name, earning_kind: "pit", base_amount: 10000, rate_percent: 18, amount: 1800 }, { employee: employee.name, earning_kind: "military_levy", base_amount: 10000, rate_percent: 5, amount: 500 }],
		contributions: [{ employee: employee.name, earning_kind: "ssc", base_amount: 10000, rate_percent: 22, amount: 2200, ...base }],
	};
	const posted = await api.submit(accrual).then(() => "", (e) => e.message);
	expect.soft(posted, "BUG ZVT-04-1: проведення нарахування зарплати").toBe("");
	await desk.open();
	const rows = await V.report_or_empty(desk, "Unified Tax Calculation", { organization: w.org.name, report_kind: "tax_calc_pit", year: 2026, period_number: 3, report_type: "original" }, 2500);
	const row = rows.find((r) => r.income_code === "101");
	expect.soft([row?.accrued, row?.pit_accrued, row?.military_levy_accrued], "BUG ZVT-04-2: ознака доходу 101: нараховано, ПДФО 18 %, ВЗ 5 %").toEqual([10000, 1800, 500]);
	const ssc = await V.report_or_empty(desk, "Unified Tax Calculation", { report_kind: "ssc_report" }, 2500);
	expect.soft(ssc.find((r) => r.ssc_base === 10000)?.ssc_accrued, "BUG ZVT-04-2: ЄСВ 22 % від бази 10 000").toBe(2200);
});

test("ZVT-05 XML для ДПС, підпис КЕП, журнал поданих", async ({ page, desk, api, admin, tag }) => {
	// BUG ZVT-05-1: сторінки «Експорт XML» і «Подання звітності» порожні: ні вибору документів, ні команд «Підписати і надіслати» — docs/тестування/дефекти/ZVT-05-1.md
	test.fail(true, "BUG ZVT-05-1");
	await desk.open();
	// справжнього подання в ДПС немає, КЕП — лише тестовий ЦСК ІІТ (недоступний в середовищі): перевіряється наявність засобів у інтерфейсі
	await test.step("журнал поданих звітів відкривається; архів лише для читання (видаляти не можна)", async () => {
		await desk.open_list("Signed Document");
		expect(await desk.active().innerText()).toContain("Підписаний документ");
	});
	await test.step("сторінки експорту XML і подання звітності мають елементи керування", async () => {
		for (const [route, command] of [[["tax-xml-export"], /XML|Сформувати/], [["reporting-submission"], /Підписати і надіслати/]]) {
			await desk.open_route(route);
			await page.waitForTimeout(1500);
			const text = await desk.active().innerText();
			expect.soft(command.test(text), `BUG ZVT-05-1: сторінка ${route[0]}: ${text.slice(0, 80).replace(/\s+/g, " ")}`).toBe(true);
		}
	});
});

test("ZVT-06 Книга обліку доходів (і витрат): записи за документами, підсумки по кварталах", async ({ desk, api, admin, tag }) => {
	// BUG ZVT-06-1: звіти «Книга обліку доходів» і «Книга обліку доходів і витрат» не мають виконання — docs/тестування/дефекти/ZVT-06-1.md
	const fop = await V.make_fop(api, admin, tag, { receipts: [{ amount: 1200, date: "2026-02-10" }, { amount: 600, date: "2026-05-10" }] });
	const entries = await book(admin, fop.org.name);
	expect(entries.map((e) => e.entry_kind), "оплати покупців — доходи в книзі").toEqual(["income", "income"]);
	const general = await V.make_fop(api, admin, `${tag}-З`, { tax_system: "general", receipts: [{ amount: 1200, date: "2026-02-10" }] });
	await desk.open();
	const rows = await V.report_or_empty(desk, "Income Book", { organization: fop.org.name, year: 2026 });
	const docs = rows.filter((r) => r.source_document).map((r) => r.source_document);
	expect.soft(docs, "BUG ZVT-06-1: КОД — документи-джерела записів").toEqual(entries.map((e) => e.source_document));
	const expense_rows = await V.report_or_empty(desk, "Income Expense Book", { organization: general.org.name, year: 2026, section: "All" });
	expect.soft(expense_rows.length, "BUG ZVT-06-1: КОДВ ФОП на загальній системі — є записи доходів").toBeGreaterThan(0);
});
