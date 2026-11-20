// Розділ 10 «Фінанси і бухоблік» (бухоблік) docs/тестування/сценарії-e2e.md (BUH-01…BUH-04).
// Очікування — з docs/бухоблік (проводки-документів.md, параметри-бухобліку.md, звіт-осв.md, звіт-осв-по-рахунку.md, звіт-картка-рахунку.md,
// звіт-журнал-проводок.md, операція-бухгалтерська.md, закриття-періоду.md, звіт-ф1-баланс.md, звіт-ф2-фінансові-результати.md).
// Дані — через API з унікальним tag, окрема організація кожного сценарію з бухобліком від першого дня звітного місяця;
// основний документ сценарію користувач заповнює і проводить у формі, звіти відкриває в браузері.
const { test, expect } = require("../lib/fixtures");
const { round2 } = require("../lib/data");
const S = require("../lib/sales");
const F = require("../lib/fin");

// the organization of the form: the field is shown only with «Облік за кількома організаціями» (off on the test site and it cannot be
// switched off once the site has several organizations), so the organization of the test goes into the model of the form
async function set_organization(desk, org) {
	if (await desk.field("organization").isVisible().catch(() => false)) await desk.fill_link("organization", org.title);
	else await desk.model_set({ organization: org.name });
	expect(await desk.value("organization")).toBe(org.name);
}

// the empty rows of a table (Tab out of the last cell adds one) are removed, as the user deletes them
async function drop_empty(desk, table, field) {
	await desk.page.evaluate(([t, f]) => {
		cur_frm.fields_dict[t].grid.grid_rows.filter((r) => !r.doc[f]).forEach((r) => r.remove());
		cur_frm.refresh_field(t);
	}, [table, field]);
	await desk.idle();
}

// the report is opened in the browser with these filters: true when its filters are drawn (a report that cannot be drawn gives false)
async function report_opens(desk, name, filters) {
	await desk.page.evaluate((f) => (frappe.route_options = f), filters);
	await desk.open_route(["query-report", name]);
	return desk.page
		.waitForFunction((n) => frappe.query_report && frappe.query_report.report_name === n && frappe.query_report.filters && frappe.query_report.filters.length, name, { timeout: 15000 })
		.then(() => true, () => false);
}

// all the lines of the ledger of an organization: [{ registrar, rule, dr, cr, amount }]
async function org_entries(api, org) {
	const rows = await api.list("Ledger Entry", { filters: { organization: org }, fields: ["registrar", "rule_code", "account_dr", "account_cr", "amount", "posting_date"], order_by: "posting_date asc, creation asc" });
	return rows.map((x) => ({ registrar: x.registrar, rule: x.rule_code, dr: x.account_dr, cr: x.account_cr, amount: x.amount, date: x.posting_date }));
}

// the sums of the lines by account: { "281": { dr, cr } }
function by_account(entries) {
	const out = {};
	for (const x of entries) {
		(out[x.dr] ||= { dr: 0, cr: 0 }).dr = round2(out[x.dr].dr + x.amount);
		(out[x.cr] ||= { dr: 0, cr: 0 }).cr = round2(out[x.cr].cr + x.amount);
	}
	return out;
}

test("BUH-01 Проводки документів: кожен основний документ формує бухгалтерські проводки", async ({ page, desk, api, admin, tag }) => {
	const trade = await F.make_trade(api, admin, tag, { other_expenses: 100 });
	const one = async (doc) => F.ledger_entries(api, doc.name);
	await test.step("закупівля: Прибуткова накладна — ПН-1 Дт 281 Кт 631 на суму рядків", async () => {
		expect(await one(trade.receipt)).toEqual([{ rule: "ПН-1", dr: "281", cr: "631", amount: 120 }]);
		expect(await one(trade.receipt2)).toEqual([{ rule: "ПН-1", dr: "281", cr: "631", amount: 240 }]);
	});
	await test.step("продаж: Видаткова накладна — ВН-1 Дт 361 Кт 702 (виручка), ВН-4 Дт 902 Кт 281 (собівартість при проведенні)", async () => {
		expect(await one(trade.sale)).toEqual([
			{ rule: "ВН-1", dr: "361", cr: "702", amount: 144 },
			{ rule: "ВН-4", dr: "902", cr: "281", amount: 40 },
		]);
	});
	await test.step("гроші: Надходження в касу (аванс покупця) — ПКО-2 Дт 301 Кт 681; Видаток з каси (оплата постачальнику) — ВКО-1 Дт 631 Кт 301", async () => {
		expect(await one(trade.fund)).toEqual([{ rule: "ПКО-2", dr: "301", cr: "681", amount: 1000 }]);
		expect(await one(trade.payment)).toEqual([{ rule: "ВКО-1", dr: "631", cr: "301", amount: 60 }]);
	});
	await test.step("фінанси: Інші витрати — ІВ-1 Дт рахунок витрат класу 9 Кт 631", async () => {
		const [line, ...rest] = await one(trade.expenses);
		expect(rest).toEqual([]);
		expect([line.rule, line.cr, line.amount]).toEqual(["ІВ-1", "631", 120]);
		expect(line.dr, "рахунок витрат за статтею «Оренда»").toMatch(/^9/);
	});
	let draft;
	await test.step("документ проводиться в браузері: проводки з'являються разом із проведенням", async () => {
		draft = await api.insert(await F.other_expenses_doc(api, `${tag}-Ч`, trade, 50));
		expect(await F.ledger_entries(api, draft.name), "чернетка проводок не має").toEqual([]);
		await desk.open();
		await desk.open_form("Other Expenses", draft.name);
		await desk.post();
		expect(await F.ledger_entries(api, draft.name)).toEqual([{ rule: "ІВ-1", dr: expect.stringMatching(/^9/), cr: "631", amount: 60 }]);
	});
	await test.step("скасування проведення видаляє проводки документа", async () => {
		await api.call("frappe.client.cancel", { doctype: "Other Expenses", name: draft.name });
		expect(await F.ledger_entries(api, draft.name)).toEqual([]);
	});
	await test.step("позначка «Відображати в бухобліку» знята — проводок немає (А1а)", async () => {
		const doc = await F.post_other_expenses(api, `${tag}-Н`, trade, 30, { reflect_in_ledger: 0 });
		expect(doc.docstatus).toBe(1);
		expect(await F.ledger_entries(api, doc.name)).toEqual([]);
	});
	await test.step("організація, що не веде бухоблік, — проводок немає й помилки немає (А1, п. 1)", async () => {
		const plain = await F.make_ledger_org(admin, `${tag}-Б`, { ledger: false });
		const other = await F.make_trade(api, admin, `${tag}-Б`, { org: plain, other_expenses: 40 });
		expect(other.receipt.docstatus).toBe(1);
		for (const doc of [other.receipt, other.sale, other.payment, other.expenses]) expect(await F.ledger_entries(api, doc.name), doc.name).toEqual([]);
	});
});

test("BUH-02 ОСВ, ОСВ по рахунку, картка рахунку, журнал проводок", async ({ page, desk, api, admin, tag }) => {
	test.fail(true, "BUG BUH-02-1");
	test.fail(true, "BUG BUH-02-2");
	const p = F.period();
	const trade = await F.make_trade(api, admin, tag, { other_expenses: 100 });
	const entries = await org_entries(api, trade.org.name);
	const sums = by_account(entries);
	const total = round2(entries.reduce((s, x) => s + x.amount, 0));
	const period = { date_from: p.from, date_to: p.to };
	expect(entries.length, "проводки циклу: ПКО, 2 × ПН, ВН (2), ВКО, ІВ").toBe(7);
	await desk.open();
	await test.step("ОСВ: обороти й сальдо кожного рахунку = проводки; Σ оборотів Дт = Σ оборотів Кт = Σ проводок", async () => {
		const rows = await S.report(desk, "Ledger Trial Balance", { ...period, organizations: [trade.org.name] });
		const leaf = rows.filter((r) => r.account_code && sums[r.account_code]);
		expect(leaf.map((r) => r.account_code).sort(), "рахунки з рухом").toEqual(Object.keys(sums).sort());
		for (const r of leaf) {
			const s = sums[r.account_code];
			expect([r.opening_dr, r.opening_cr, r.turnover_dr, r.turnover_cr], `рахунок ${r.account_code}: сальдо на початок і обороти`).toEqual([0, 0, s.dr, s.cr]);
			const net = round2(s.dr - s.cr);
			expect([r.closing_dr, r.closing_cr], `рахунок ${r.account_code}: сальдо на кінець = початок + обороти`).toEqual(net >= 0 ? [net, 0] : [0, -net]);
		}
		expect(round2(leaf.reduce((s, r) => s + r.turnover_dr, 0))).toBe(total);
		expect(round2(leaf.reduce((s, r) => s + r.turnover_cr, 0))).toBe(total);
		// the control line of the report, if it has one
		const control = rows.find((r) => r.is_total || r.account === "Всього" || r.account === "Разом");
		if (control) expect([control.turnover_dr, control.turnover_cr]).toEqual([total, total]);
	});
	await test.step("ОСВ по рахунку 631: за контрагентом — Дт 60 (оплата), Кт 480 (3 накладні й витрати); за документами розрахунків — по рядку на документ", async () => {
		const by_account_filters = { ...period, organizations: [trade.org.name], account: "631" };
		// BUG BUH-02-1: звіт «ОСВ по рахунку» не відкривається в браузері — фільтр «subconto_filters» (Code/JSON) не малюється, форма фільтрів падає з TypeError
		// (Page.add_field) — docs/тестування/дефекти/BUH-02-1.md; дані звіту далі перевіряються запитом звіту до сервера
		expect.soft(await report_opens(desk, "Ledger Account Trial Balance", by_account_filters), "BUG BUH-02-1: звіт «ОСВ по рахунку» відкрито в браузері").toBe(true);
		const rows = await F.run_report(api, "Ledger Account Trial Balance", by_account_filters);
		const top = rows.find((r) => r.indent === 0);
		expect([top.turnover_dr, top.turnover_cr]).toEqual([60, 480]);
		const docs = rows.filter((r) => r.object_kind === "settlement_document" && r.object_value);
		expect(docs.map((r) => [r.object_value, r.turnover_cr]).sort()).toEqual(
			[[trade.receipt.name, 120], [trade.receipt2.name, 240], [trade.expenses.name, 120]].sort()
		);
	});
	await test.step("картка рахунку 631: по рядку на проводку у порядку дати, кореспонденція, сальдо наростаючим підсумком 420 Кт", async () => {
		const card = { ...period, organization: trade.org.name, account: "631", side: "both", limit: 5000 };
		// BUG BUH-02-2: звіт «Картка рахунку» не відкривається в браузері — фільтр «subconto_filters» має тип Table без таблиці, форма фільтрів падає
		// з TypeError (Grid.setup_fields) — docs/тестування/дефекти/BUH-02-2.md; дані звіту далі перевіряються запитом звіту до сервера
		expect.soft(await report_opens(desk, "Ledger Account Card", card), "BUG BUH-02-2: звіт «Картка рахунку» відкрито в браузері").toBe(true);
		const rows = await F.run_report(api, "Ledger Account Card", card);
		const lines = rows.filter((r) => r.registrar_name);
		expect(lines.map((r) => [r.registrar_name, r.corr_account, r.debit, r.credit])).toEqual([
			[trade.receipt.name, "281", 0, 120],
			[trade.receipt2.name, "281", 0, 240],
			[trade.payment.name, "301", 60, 0],
			[trade.expenses.name, expect.stringMatching(/^9/), 0, 120],
		]);
		expect(lines.map((r) => r.running_balance)).toEqual(["120,00 К", "360,00 К", "300,00 К", "420,00 К"]);
		expect(rows[0].registrar, "перший рядок — сальдо на початок").toBe("Сальдо на початок");
		const debit_only = await F.run_report(api, "Ledger Account Card", { ...card, side: "debit" });
		expect(debit_only.filter((r) => r.registrar_name).map((r) => r.registrar_name), "лише проводки з Дт 631").toEqual([trade.payment.name]);
	});
	await test.step("журнал проводок: усі проводки організації з правилами; відбір за кодом правила і за реєстратором", async () => {
		const rows = (await S.report(desk, "Ledger Journal", { ...period, organizations: [trade.org.name], limit: 5000 })).filter((r) => r.rule_code);
		expect(rows.map((r) => [r.registrar, r.rule_code, r.account_dr, r.account_cr, r.amount]).sort()).toEqual(
			entries.map((x) => [x.registrar, x.rule, x.dr, x.cr, x.amount]).sort()
		);
		await desk.close_all();
		const by_rule = await S.report(desk, "Ledger Journal", { ...period, organizations: [trade.org.name], rule_code: "ВН-1", limit: 5000 });
		expect(by_rule.filter((r) => r.rule_code).map((r) => [r.registrar, r.amount])).toEqual([[trade.sale.name, 144]]);
		await desk.close_all();
		const by_doc = await S.report(desk, "Ledger Journal", { ...period, organizations: [trade.org.name], registrar_type: "Sales Shipment", registrar: trade.sale.name, limit: 5000 });
		expect(by_doc.filter((r) => r.rule_code).map((r) => r.rule_code).sort()).toEqual(["ВН-1", "ВН-4"]);
		await desk.close_all();
		const manual = await S.report(desk, "Ledger Journal", { ...period, organizations: [trade.org.name], manual_only: 1, limit: 5000 });
		expect(manual.filter((r) => r.rule_code), "ручних проводок немає").toEqual([]);
	});
});

test("BUH-03 Бухгалтерська операція: ручні проводки", async ({ page, desk, api, admin, tag }) => {
	const org = await F.make_ledger_org(admin, tag);
	const today = F.period().today;
	let name;
	await desk.open();
	await test.step("нова форма «Бухгалтерська операція»: зміст і проводка Дт 000 Кт 401 на 1000 (статутний капітал)", async () => {
		await desk.new_doc("Ledger Operation");
		await set_organization(desk, org);
		await desk.fill("operation_content", `Статутний капітал ${tag}`);
		// Tab out of the content field opens the list of the next field («Відповідальний»): closed before the table is used
		await page.keyboard.press("Escape");
		await desk.show_field("entries");
		await desk.add_row("entries");
		await desk.fill_cell("entries", 1, "account_dr", "000", { link: true });
		await desk.fill_cell("entries", 1, "account_cr", "401", { link: true });
		await desk.fill_cell("entries", 1, "amount", 1000);
		await drop_empty(desk, "entries", "amount");
		expect(await desk.row_value("entries", 1, "account_dr")).toBe("000");
		expect(await desk.row_value("entries", 1, "account_cr")).toBe("401");
	});
	await test.step("проведення: сума документа 1000, одна ручна проводка без згортання", async () => {
		name = await desk.write();
		await desk.post();
		const doc = await api.get_doc("Ledger Operation", name);
		expect(doc.docstatus).toBe(1);
		expect(doc.document_amount, "сума документа = Σ проводок").toBe(1000);
		const lines = await api.list("Ledger Entry", { filters: { registrar: name }, fields: ["account_dr", "account_cr", "amount", "is_manual", "organization", "posting_date"] });
		expect(lines).toEqual([{ account_dr: "000", account_cr: "401", amount: 1000, is_manual: 1, organization: org.name, posting_date: today }]);
	});
	await test.step("журнал проводок: проводка — у відборі «Лише ручні», ОСВ показує рахунок 401 із кредитовим сальдо 1000", async () => {
		const rows = await S.report(desk, "Ledger Journal", { date_from: today.slice(0, 8) + "01", date_to: today, organizations: [org.name], manual_only: 1, limit: 5000 });
		expect(rows.filter((r) => r.account_dr).map((r) => [r.registrar, r.account_dr, r.account_cr, r.amount])).toEqual([[name, "000", "401", 1000]]);
		const osv = await S.report(desk, "Ledger Trial Balance", { date_from: today.slice(0, 8) + "01", date_to: today, organizations: [org.name] });
		const row = osv.find((r) => r.account_code === "401");
		expect([row?.turnover_cr, row?.closing_cr]).toEqual([1000, 1000]);
	});
	await test.step("перевірки: порожня таблиця, організація без бухобліку", async () => {
		const head = { doctype: "Ledger Operation", organization: org.name, posting_date: today, operation_content: `Перевірка ${tag}` };
		expect(await F.refused(api.submit({ ...head, entries: [] })), "«Не заповнено жодної проводки»").toMatch(/проводки/);
		const plain = await F.make_ledger_org(admin, `${tag}-Б`, { ledger: false });
		expect(await F.refused(api.submit({ ...head, organization: plain.name, entries: [{ account_dr: "000", account_cr: "401", amount: 10 }] })), "«Організація … не веде бухоблік»").toMatch(/не веде бухоблік/);
	});
	await test.step("скасування проведення видаляє проводки документа", async () => {
		await api.call("frappe.client.cancel", { doctype: "Ledger Operation", name });
		expect(await F.ledger_entries(api, name)).toEqual([]);
	});
});

test("BUH-04 Закриття періоду, Ф1 і Ф2", async ({ page, desk, api, admin, tag }) => {
	test.fail(true, "BUG BUH-04-1");
	const p = F.period();
	const trade = await F.make_trade(api, admin, tag, { other_expenses: 100 });
	// the management closing of the month comes first (К0): it gives the final cost of the sale
	await F.close_month(api, trade.org.name, { lock_after: 0 });
	let closing;
	await desk.open();
	await test.step("нова форма «Закриття періоду»: організація і місяць; проведення = «Виконати закриття» всіх кроків К0–К5", async () => {
		await desk.new_doc("Ledger Period Closing");
		await set_organization(desk, trade.org);
		// місяць і дата документа — у модель форми (вибір місяця в формі — BUG BUH-04-1 нижче): кроки заповнює сервер при записі
		// (the rows of the steps the new form draws are not in its model: a refresh of the form fails, so the values are put in without one)
		await page.evaluate(([v, d]) => {
			cur_frm.doc.steps = [];
			Object.assign(cur_frm.doc, { period: v, posting_date: d, posting_time: "23:59:59" });
			cur_frm.dirty();
		}, [p.from, p.to]);
		await desk.write();
		await desk.post();
		closing = await desk.value("name");
		const steps = await page.evaluate(() => JSON.parse(JSON.stringify(cur_frm.doc.steps || [])));
		expect(Object.fromEntries(steps.map((x) => [x.step, x.state]))).toEqual({
			check: "done", cost_adjustment: "done", fx_revaluation: "done", production_costs: "done", close_income_expense: "done", close_result: "done",
		});
		expect(await desk.value("closing_state")).toBe("done");
	});
	await test.step("проводки кроків: К1 коригування собівартості 40 → 60; К4 закриття доходів і витрат на 791; К5 результат (збиток) на 442", async () => {
		expect(await F.ledger_entries(api, closing)).toEqual([
			{ rule: "К1", dr: "902", cr: "281", amount: 20 },
			{ rule: "К4", dr: "702", cr: "791", amount: 144 },
			{ rule: "К4", dr: "791", cr: "902", amount: 60 },
			{ rule: "К4", dr: "791", cr: "92", amount: 120 },
			{ rule: "К5", dr: "442", cr: "791", amount: 36 },
		]);
		const sums = by_account(await org_entries(api, trade.org.name));
		const net = (a) => round2((sums[a]?.dr || 0) - (sums[a]?.cr || 0));
		expect([net("702"), net("902"), net("92"), net("791")], "після закриття рахунки доходів, витрат і 79 без сальдо").toEqual([0, 0, 0, 0]);
		expect(net("442"), "збиток періоду = 144 − 60 − 120").toBe(36);
	});
	await test.step("Ф2 за квартал: чистий дохід 144, собівартість 60, інші витрати 120, фінансовий результат −36", async () => {
		const rows = await S.report(desk, "Income Statement F2", { organization: trade.org.name, report_date: p.quarter_end, statement_form: "small", unit: "грн" });
		const line = (code) => rows.find((r) => r.line_code === code)?.current;
		expect([line("2000"), line("2050"), line("2165"), line("2290"), line("2350")]).toEqual([144, 60, 120, -36, -36]);
		expect(line("2285"), "разом витрати").toBe(180);
	});
	await test.step("Ф1 на кінець кварталу: товари 300, дебіторка 144, готівка 940; збиток −36; кредиторка 420, аванси 1000; баланс активу = пасиву", async () => {
		const rows = await S.report(desk, "Balance Sheet F1", { organization: trade.org.name, report_date: p.quarter_end, statement_form: "small", unit: "грн" });
		const line = (code) => rows.find((r) => r.line_code === code)?.closing;
		expect([line("1104"), line("1125"), line("1166"), line("1420"), line("1615"), line("1635")]).toEqual([300, 144, 940, -36, 420, 1000]);
		expect(line("1300"), "баланс активу").toBe(1384);
		expect(line("1900"), "баланс пасиву = актив").toBe(line("1300"));
	});
	await test.step("наступне закриття неможливе без попереднього: організація з параметрами з початку року — «Спершу закрийте …»", async () => {
		const early = await F.make_ledger_org(admin, `${tag}-Р`);
		const ledger = await api.list("Ledger Policy", { filters: { organization: early.name }, fields: ["name"] });
		await admin.update("Ledger Policy", ledger[0].name, { period: "2026-01-01" });
		const failed = await api.submit({ doctype: "Ledger Period Closing", organization: early.name, period: p.from, posting_date: p.to, posting_time: "23:59:59" });
		const check = failed.steps.find((x) => x.step === "check");
		expect([failed.closing_state, check.state], "перевірка К0 не пройдена").toEqual(["error", "error"]);
		expect(check.message).toMatch(/Спершу закрийте/);
	});
	await test.step("скасування закриття: проводки кроків видаляються, ОСВ знову має обороти доходів і витрат", async () => {
		await api.call("frappe.client.cancel", { doctype: "Ledger Period Closing", name: closing });
		expect(await F.ledger_entries(api, closing)).toEqual([]);
		const sums = by_account(await org_entries(api, trade.org.name));
		expect(sums["791"], "рахунок 79 без проводок").toBeUndefined();
	});
	await test.step("форма закриття: вибір місяця заповнює кроки, і форма записується", async () => {
		// BUG BUH-04-1: форма заповнює «Кроки» при виборі місяця, але запис падає з TypeError у консолі (рядки кроків не в моделі форми) —
		// docs/тестування/дефекти/BUH-04-1.md
		const other = await F.make_ledger_org(admin, `${tag}-Ф`);
		await desk.new_doc("Ledger Period Closing");
		await set_organization(desk, other);
		await desk.show_field("period");
		await page.evaluate((v) => cur_frm.set_value("period", v), p.from);
		await expect.poll(() => desk.value("period"), { message: "місяць закриття" }).toBe(p.from);
		const saved = await desk.write().then(() => true, () => false);
		expect.soft(saved, "BUG BUH-04-1: форму закриття записано з кроками, що заповнила форма").toBe(true);
	});
});
