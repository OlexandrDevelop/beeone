// Розділ 10 «Фінанси і бухоблік» (фінанси) docs/тестування/сценарії-e2e.md (FIN-01…FIN-05).
// Очікування — з docs/фінанси (інші-витрати.md, закриття-місяця.md, заборона-редагування.md, звіт-прибутки-і-збитки.md, звіт-баланс.md,
// звіт-оборотно-сальдова-відомість.md, операція.md, управлінський-план-рахунків.md, регістр-управлінський.md).
// Дані — через API з унікальним tag, окрема організація кожного сценарію (закриття місяця блокує період організації, а не сайту);
// основний документ сценарію користувач заповнює і проводить у формі, звіти відкриває в браузері.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs, make_counterparty, make_contract, moves, balance, today, round2 } = require("../lib/data");
const S = require("../lib/sales");
const F = require("../lib/fin");

// the organization of the form: the field is shown only with «Облік за кількома організаціями» (off on the test site, and it cannot be
// switched off again once the site has several organizations), so the organization of the test goes into the model of the form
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

// a link field of the form wherever it is (on any tab): the user picks the value
async function pick(desk, field, text) {
	await desk.show_field(field);
	await desk.fill_link(field, text);
}

test("FIN-01 Інші витрати: стаття, напрям, витрати у звіті", async ({ page, desk, api, admin, tag }) => {
	test.fail(true, "BUG FIN-01-1");
	const trade = await F.make_trade(api, admin, tag, { post_expenses: false });
	const rent = await api.exists("Income Expense Item", { predefined_id: "rent" });
	const item_title = (await api.get_doc("Income Expense Item", rent)).title;
	const overhead = await api.exists("Business Line", { predefined_id: "overhead" });
	const line_title = (await api.get_doc("Business Line", overhead)).title;
	let name;
	{
		await desk.open();
		await test.step("нова форма «Інші витрати»: організація, постачальник і договір, рядок «Оренда» 1000 на напрямі «Загальногосподарські витрати»", async () => {
			await desk.new_doc("Other Expenses");
			await set_organization(desk, trade.org);
			await pick(desk, "counterparty", trade.sup.counterparty.counterparty_name);
			await desk.change("counterparty", null, async () => (await desk.value("contract")) === trade.sup.contract.name);
			if (!(await desk.value("contract"))) await desk.model_set({ contract: trade.sup.contract.name });
			await desk.show_field("expenses");
			await desk.add_row("expenses");
			await desk.fill_cell("expenses", 1, "income_expense_item", item_title, { link: true });
			await desk.change("expenses.income_expense_item", 1, async () => !!(await desk.row_value("expenses", 1, "description")));
			if (!(await desk.row_value("expenses", 1, "description"))) await desk.fill_cell("expenses", 1, "description", `Оренда ${tag}`);
			await desk.fill_cell("expenses", 1, "business_line", line_title, { link: true });
			await desk.fill_cell("expenses", 1, "amount", 1000);
			await desk.change("expenses.amount", 1, async () => (await desk.value("document_amount")) > 0);
			expect(await desk.row_value("expenses", 1, "income_expense_item"), "стаття витрат рядка").toBe(rent);
			expect(await desk.row_value("expenses", 1, "business_line"), "напрям діяльності рядка").toBe(overhead);
		});
		await test.step("запис і проведення: документ проведено, сума документа = Σ «Всього»", async () => {
			await drop_empty(desk, "expenses", "income_expense_item");
			name = await desk.write();
			await desk.post();
			const doc = await api.get_doc("Other Expenses", name);
			expect(doc.docstatus).toBe(1);
			expect(doc.expenses.map((x) => [x.income_expense_item, x.business_line, x.amount])).toEqual([[rent, overhead, 1000]]);
			expect(doc.document_amount, "сума документа = Σ «Всього» (А1)").toBe(round2(doc.expenses.reduce((s, x) => s + x.total, 0)));
		});
	}
	await test.step("рухи: «Доходи і витрати» — витрата 1000 за статтею і напрямом без ПДВ; борг постачальнику; управлінська проводка", async () => {
		const costs = await moves(api, "Income Expense", name, ["organization", "income_expense_item", "business_line", "expense", "income"]);
		expect(costs, "Доходи і витрати: оборот-витрата за рядком (без ПДВ)").toEqual([{ organization: trade.org.name, income_expense_item: rent, business_line: overhead, expense: 1000, income: 0 }]);
		const doc = await api.get_doc("Other Expenses", name);
		const debt = await moves(api, "Supplier Settlements", name, ["counterparty", "contract", "settlement_type", "amount", "direction"]);
		expect(debt, "Розрахунки з постачальниками: Прихід боргу на суму документа").toEqual([
			{ counterparty: trade.sup.counterparty.name, contract: trade.sup.contract.name, settlement_type: "debt", amount: doc.document_amount, direction: "receipt" },
		]);
		const mgmt = await F.management_entries(api, name);
		expect(mgmt, "Управлінський: Дт 70 (витрати) Кт 31.1 (борг постачальнику), сума без ПДВ").toEqual([{ dr: "70", cr: "31.1", amount: 1000 }]);
	});
	await test.step("витрати у звіті «Прибутки і збитки» (період від минулого місяця до сьогодні; документ — сьогоднішній): стаття «Оренда» 1000", async () => {
		const p = F.period();
		const rows = await S.report(desk, "Profit And Loss", { organization: trade.org.name, period_from: p.from, period_to: p.today, source: "Доходи і витрати", periodicity: "none", allocate_indirect: 0, variant: "За статтями" });
		const line = rows.find((r) => r.row_label === item_title);
		expect(line, "рядок статті «Оренда» у звіті").toBeTruthy();
		expect(line.amount).toBe(1000);
		const total = rows.find((r) => r.row_label === "Чистий фінансовий результат");
		// дохід 120 (4 × 30); собівартість реалізації визнає лише закриття місяця (docs/фінанси/регістр-доходи-і-витрати.md:54), витрати 1000
		expect(total.net_result, "чистий результат = доходи − усі витрати").toBe(120 - 1000);
	});
	await test.step("перевірки документа: стаття доходу не є статтею витрат; сума документа більша за нуль", async () => {
		const income_item = await api.exists("Income Expense Item", { predefined_id: "other_income" });
		const base = (rows) => ({
			doctype: "Other Expenses", organization: trade.org.name, counterparty: trade.sup.counterparty.name, contract: trade.sup.contract.name, posting_date: today(), currency: "UAH",
			exchange_rate: 1, exchange_multiplicity: 1, amount_includes_vat: 0, expenses: rows,
		});
		const row = (values) => ({ income_expense_item: rent, description: "Перевірка", business_line: overhead, amount: 10, vat_rate: trade.r.vat_rate, vat_amount: 2, total: 12, ...values });
		expect(await F.refused(api.insert(base([row({ income_expense_item: income_item })]))), "«Стаття … не є статтею витрат»").toMatch(/не є статтею витрат/);
		expect(await F.refused(api.insert(base([row({ amount: 0, vat_amount: 0, total: 0 })]))), "«Сума … має бути більшою за нуль»").toMatch(/більшою за нуль/);
	});
	// BUG FIN-01-1: форма «Інші витрати» не виконує «При зміні» (договір контрагента, опис статті, суми рядка) — docs/тестування/дефекти/FIN-01-1.md
	expect.soft(desk.missed || [], "BUG FIN-01-1: «При зміні» полів форми «Інші витрати» виконано формою").toEqual([]);
});

// the rows of a table of the form as the model keeps them
const form_rows = (desk, table) => desk.page.evaluate((t) => JSON.parse(JSON.stringify(cur_frm.doc[t] || [])), table);

test("FIN-02 Закриття місяця: кроки, собівартість, фінрезультат, заборона редагування", async ({ page, desk, api, admin, tag }) => {
	test.fail(true, "BUG FIN-02-1");
	const p = F.period();
	const trade = await F.make_trade(api, admin, tag, { other_expenses: 100 });
	const cost_of_goods = await api.exists("Income Expense Item", { predefined_id: "cost_of_goods" });
	let closing;
	await desk.open();
	await test.step("нова форма «Закриття місяця»: організація, місяць, «Встановити дату заборони» і дата заборони", async () => {
		await desk.new_doc("Month Closing");
		await set_organization(desk, trade.org);
		await desk.show_field("lock_after");
		await desk.field("lock_after").locator("input[data-fieldtype=Check]").check();
		await desk.show_field("period_month");
		// the month is a date field of the form: the value goes in through the field control (as the date picker does), triggering «При зміні»
		await page.evaluate((v) => cur_frm.set_value("period_month", v), p.from);
		await expect.poll(() => desk.value("period_month"), { message: "місяць закриття" }).toBe(p.from);
		// дата заборони після закриття — останній день місяця, лише читання (docs/фінанси/закриття-місяця.md, «Дата заборони після закриття»)
		await desk.change("period_month", null, async () => (await desk.value("lock_date_target")) === p.to);
		// BUG FIN-02-1: форма не виконує «При зміні» місяця (дата документа і дата заборони не перераховуються) — docs/тестування/дефекти/FIN-02-1.md
		expect.soft(await desk.value("lock_date_target"), "BUG FIN-02-1: дата заборони = останній день місяця").toBe(p.to);
		expect.soft(await desk.value("posting_date"), "BUG FIN-02-1: дата документа = останній день місяця").toBe(p.to);
		expect(await desk.value("cost_method"), "метод собівартості — з облікової політики організації (docs/фінанси/закриття-місяця.md, «Метод собівартості»)").toBe("average_month");
	});
	await test.step("проведення = виконання кроків: стан «Закрито», кроки перевірки, собівартості, розподілу, фінрезультату й блокування виконано", async () => {
		await desk.write();
		expect(await desk.value("lock_date_target"), "дата заборони після запису = останній день місяця").toBe(p.to);
		await desk.post();
		closing = await desk.value("name");
		expect(await desk.value("closing_state")).toBe("closed");
		const steps = Object.fromEntries((await form_rows(desk, "steps")).map((x) => [x.step, x.step_state]));
		expect(steps).toMatchObject({ check: "done", cost: "done", distribution: "done", financial_result: "done", lock: "done" });
		expect(await form_rows(desk, "issues"), "зауважень перевірки немає").toEqual([]);
	});
	await test.step("собівартість: середня за місяць (10 × 10 і 10 × 20 → 15), продаж 4 шт. — 60; коригування оцінки 40 → 60 у «Запасах» і «Продажах»", async () => {
		const costs = await api.list("Income Expense", { filters: { organization: trade.org.name, registrar_type: "Month Closing", registrar: closing, income_expense_item: cost_of_goods }, fields: ["expense"] });
		expect(costs.map((x) => x.expense), "Доходи і витрати: собівартість реалізації за статтею «Собівартість реалізації»").toEqual([60]);
		expect(await F.register_total(api, "Stock", { registrar_type: "Month Closing", registrar: closing }, "amount"), "Запаси: коригування видатку").toBe(-20);
		expect(await F.register_total(api, "Stock", { registrar_type: "Month Closing", registrar: closing }, "qty")).toBe(0);
		const sales = await api.list("Sales Register", { filters: { registrar: closing }, fields: ["sales_document", "cost"] });
		expect(sales).toEqual([{ sales_document: trade.sale.name, cost: 60 }]);
	});
	await test.step("розподіл витрат: «Оренда» 100 із «Загальногосподарських витрат» на «Основну діяльність»", async () => {
		const rent = await api.exists("Income Expense Item", { predefined_id: "rent" });
		const rows = await api.list("Income Expense", { filters: { organization: trade.org.name, registrar_type: "Month Closing", registrar: closing, income_expense_item: rent }, fields: ["business_line", "expense"] });
		const by_line = Object.fromEntries(rows.map((x) => [x.business_line, x.expense]));
		expect(by_line).toEqual({ [await api.exists("Business Line", { predefined_id: "overhead" })]: -100, [await api.exists("Business Line", { predefined_id: "main_activity" })]: 100 });
	});
	await test.step("фінансовий результат: доходи 120, собівартість 60, розподілені витрати 100 → результат −40 = регістр «Доходи і витрати»", async () => {
		const fr = await api.list("Financial Result", { filters: { organization: trade.org.name, registrar: closing }, fields: ["item_group", "income", "expense", "result"] });
		const sum = (group, field) => round2(fr.filter((x) => x.item_group === group).reduce((s, x) => s + x[field], 0));
		expect(sum("income", "income")).toBe(120);
		expect(sum("cost_of_goods", "expense")).toBe(60);
		expect(round2(fr.reduce((s, x) => s + x.result, 0)), "Σ результат = Σ доходи − Σ витрати").toBe(-40);
		const ie = await api.list("Income Expense", { filters: { organization: trade.org.name }, fields: ["income", "expense"] });
		expect(round2(ie.reduce((s, x) => s + x.income - x.expense, 0))).toBe(-40);
		const mgmt = await F.management_entries(api, closing);
		expect(mgmt, "Управлінський: закриття 60 і 70 у 80, результат у 50.2 (УП-ЗМ-5…УП-ЗМ-7)").toEqual(expect.arrayContaining([{ dr: "60", cr: "80", amount: 120 }, { dr: "50.2", cr: "80", amount: 40 }].map((x) => expect.objectContaining(x))));
	});
	await test.step("заборона редагування: дата заборони = кінець місяця; документ періоду не записується, не скасовується і не створюється", async () => {
		const lock = await api.list("Period Lock", { filters: { organization: trade.org.name }, fields: ["lock_date"] });
		expect(lock.map((x) => x.lock_date)).toEqual([p.to]);
		expect(await F.refused(api.call("frappe.client.cancel", { doctype: "Other Expenses", name: trade.expenses.name })), "скасування проведеного документа закритого періоду").toMatch(/закрит/i);
		expect(await F.refused(F.post_other_expenses(api, tag, trade, 10)), "новий документ із датою закритого періоду").toMatch(/закрит/i);
		expect(await F.refused(api.update("Other Expenses", trade.expenses.name, { comment: "зміна після закриття" })), "зміна документа закритого періоду «на місці»").toMatch(/закрит/i);
		const next = await F.refused(F.post_other_expenses(api, tag, trade, 10, { posting_date: p.today }));
		expect(next, "документ наступного місяця проводиться").toBeNull();
	});
});

// the last row of a report with this label (the totals come after the lines)
const last_row = (rows, label) => [...rows].reverse().find((r) => r.row_label === label);

test("FIN-03 Прибутки і збитки, баланс (управлінські)", async ({ page, desk, api, admin, tag }) => {
	// BUG FIN-03-1: продаж і закупівля не пишуть управлінських проводок (Дт 30.1 Кт 60, Дт 20.1 Кт 31.1): баланс і ОСВ не збігаються зі звітами
	// підсистем (запаси 20.1 ≠ регістр «Запаси», обороти Кт 60 ≠ доходи, «Поточний результат» після закриття ≠ 0) — docs/тестування/дефекти/FIN-03-1.md
	// BUG FIN-04-3: звіт «Оборотно-сальдова відомість» у браузері падає з AttributeError SHOW_BOTH у контролі звіту — docs/тестування/дефекти/FIN-04-3.md
	test.fail(true, "BUG FIN-03-1");
	test.fail(true, "BUG FIN-04-3");
	const p = F.period();
	const trade = await F.make_trade(api, admin, tag, { other_expenses: 100 });
	await F.close_month(api, trade.org.name, { lock_after: 0 });
	const filters = { organization: trade.org.name, period_from: p.from, period_to: p.to, periodicity: "none", variant: "За статтями" };
	await desk.open();
	await test.step("«Прибутки і збитки» за статтями: доходи 120, собівартість 60, валовий прибуток 60 (рентабельність 50 %), витрати 100, чистий результат −40", async () => {
		const rows = await S.report(desk, "Profit And Loss", { ...filters, source: "Доходи і витрати" });
		expect(rows.find((r) => r.row_label === "Виручка від реалізації")?.amount, "Виручка від реалізації").toBe(120);
		expect(last_row(rows, "Собівартість реалізації")?.amount).toBe(60);
		const gross = last_row(rows, "Валовий прибуток");
		expect([gross.gross_profit, gross.margin], "валовий прибуток = доходи − собівартість; рентабельність = ВП / доходи").toEqual([60, 50]);
		expect(last_row(rows, "Оренда")?.amount, "витрати за статтею «Оренда»").toBe(100);
		expect(last_row(rows, "Чистий фінансовий результат").net_result, "чистий результат = доходи − усі витрати").toBe(-40);
	});
	await test.step("джерело «Фінансовий результат» (закритий місяць): той самий чистий результат і валовий прибуток", async () => {
		const rows = await S.report(desk, "Profit And Loss", { ...filters, source: "Фінансовий результат" });
		expect(last_row(rows, "Чистий фінансовий результат").net_result).toBe(-40);
		expect(last_row(rows, "Валовий прибуток").gross_profit).toBe(60);
		expect(last_row(rows, "Доходи")?.amount).toBe(120);
	});
	await test.step("валовий прибуток збігається зі звітом «Валовий прибуток» за ті самі відбори (виручка 120, собівартість 60)", async () => {
		const rows = await S.report(desk, "Gross Profit Report", { date_from: p.from, date_to: p.to, item: trade.item.name });
		const row = rows.find((r) => r.item === trade.item.name);
		expect([row?.revenue, row?.cost, row?.gross_profit]).toEqual([120, 60, 60]);
	});
	await test.step("«Управлінський баланс» на дату: Σ Актив = Σ Пасив, контрольний рядок «Актив − Пасив» = 0", async () => {
		const rows = await S.report(desk, "Management Balance Sheet", { organization: trade.org.name, as_of_date: p.today });
		const by = (label) => rows.find((r) => r.label === label);
		expect(by("Актив − Пасив").balance).toBe(0);
		expect(by("Σ Актив").balance).toBe(by("Σ Пасив").balance);
		// BUG FIN-03-1: запаси 20.1 мають збігатися з регістром «Запаси» (16 шт. × 15), а після закриття місяця поточного результату немає
		const stock = await F.register_total(api, "Stock", { organization: trade.org.name }, "amount");
		expect.soft(by("20.1")?.balance, "BUG FIN-03-1: 20.1 = регістр «Запаси»").toBe(stock);
		expect.soft(by("Поточний результат")?.balance ?? 0, "BUG FIN-03-1: результат місяця закрито в капітал (50.2)").toBe(0);
	});
	await test.step("ОСВ управлінська: Σ доходів звіту = обороти Кт рахунку 60", async () => {
		const rows = await S.report(desk, "Trial Balance", { organization: trade.org.name, period_from: p.from, period_to: p.to, subconto_levels: "0" });
		const row = rows.find((r) => r.account === "60");
		expect.soft(row?.turnover_credit, "BUG FIN-03-1: обороти Кт 60 = доходи 120").toBe(120);
	});
});

test("FIN-04 ОСВ управлінська: залишки рахунків = звітам підсистем", async ({ page, desk, api, admin, tag }) => {
	// BUG FIN-04-1: Надходження в касу і Видаток з каси не пишуть управлінських проводок УП-ПКО-1 і УП-ВКО-1 (Дт 10.1 / Кт 10.1) — docs/тестування/дефекти/FIN-04-1.md
	// BUG FIN-04-2: Прибуткова накладна і Видаткова накладна не пишуть управлінських проводок (Дт 20.1 Кт 31.1) — docs/тестування/дефекти/FIN-04-2.md
	// BUG FIN-04-3: звіт «Оборотно-сальдова відомість» у браузері: контроль звіту (trial_balance.checks.run) падає з AttributeError SHOW_BOTH — docs/тестування/дефекти/FIN-04-3.md
	test.fail(true, "BUG FIN-04-1");
	test.fail(true, "BUG FIN-04-2");
	test.fail(true, "BUG FIN-04-3");
	const p = F.period();
	const trade = await F.make_trade(api, admin, tag, { other_expenses: 100 });
	await F.close_month(api, trade.org.name, { lock_after: 0 });
	// рахунки без розгортання за субконто
	const next = { organization: trade.org.name, period_from: `${p.today.slice(0, 8)}01`, period_to: p.today, subconto_levels: "0" };
	const net = (r) => round2((r.closing_debit || 0) - (r.closing_credit || 0));
	await desk.open();
	const march = await S.report(desk, "Trial Balance", { organization: trade.org.name, period_from: p.from, period_to: p.to, subconto_levels: "0" });
	await test.step("структура: обороти Дт = обороти Кт, сальдо Дт = сальдо Кт, сальдо на кінець = на початок + обороти по кожному рахунку", async () => {
		const total = march.find((r) => r.is_total);
		expect(total, "підсумковий рядок").toBeTruthy();
		expect(total.turnover_debit).toBe(total.turnover_credit);
		expect(total.closing_debit).toBe(total.closing_credit);
		for (const r of march.filter((x) => x.account)) {
			const moved = round2((r.opening_debit - r.opening_credit) + (r.turnover_debit - r.turnover_credit));
			expect(net(r), `рахунок ${r.account}: сальдо на кінець = початок + обороти`).toBe(moved);
		}
	});
	await test.step("наступний період: сальдо на початок = сальдо на кінець попереднього по кожному рахунку", async () => {
		const later = await S.report(desk, "Trial Balance", next);
		for (const r of march.filter((x) => x.account && !x.is_group)) {
			const opened = later.find((x) => x.account === r.account);
			if (net(r) === 0) continue;
			expect(opened, `рахунок ${r.account} у наступному періоді`).toBeTruthy();
			expect(round2(opened.opening_debit - opened.opening_credit), `рахунок ${r.account}`).toBe(net(r));
		}
	});
	await test.step("залишки рахунків = звітам підсистем: каса 10.1 = «Грошові кошти», запаси 20.1 = «Запаси»", async () => {
		const row = (account) => march.find((r) => r.account === account);
		const cash = await F.register_total(api, "Cash Balance", { organization: trade.org.name }, "amount");
		const stock = await F.register_total(api, "Stock", { organization: trade.org.name }, "amount");
		// BUG FIN-04-1: каса 10.1 (УП-ПКО-1, УП-ВКО-1) — 1000 аванс покупця в касу − 60 оплата постачальнику
		expect.soft(row("10.1") ? net(row("10.1")) : 0, "BUG FIN-04-1: 10.1 = регістр «Грошові кошти»").toBe(cash);
		// BUG FIN-04-2: запаси 20.1 — 16 шт. × 15
		expect.soft(row("20.1") ? net(row("20.1")) : 0, "BUG FIN-04-2: 20.1 = регістр «Запаси»").toBe(stock);
	});
});

test("FIN-05 Ручна операція: проводка в управлінський облік без регістрів і бухобліку", async ({ page, desk, api, admin, tag }) => {
	// BUG FIN-05-1: форма «Операція» при записі і проведенні дає помилку JS «Cannot read properties of undefined (reading 'fieldtype')» — docs/тестування/дефекти/FIN-05-1.md
	// BUG FIN-04-3: звіт «Оборотно-сальдова відомість» у браузері падає з AttributeError SHOW_BOTH у контролі звіту — docs/тестування/дефекти/FIN-04-3.md
	test.fail(true, "BUG FIN-05-1");
	test.fail(true, "BUG FIN-04-3");
	const org = await F.make_ledger_org(admin, tag, { ledger: true });
	const today_month = { from: `${F.period().today.slice(0, 8)}01`, to: F.period().today };
	const own = (name) => ({ registrar_type: "Manual Operation", registrar: name });
	let name;
	await desk.open();
	await test.step("нова форма «Операція»: зміст і проводка Дт 00 Кт 50.1 на 500 (введення залишку)", async () => {
		await desk.new_doc("Manual Operation");
		await set_organization(desk, org);
		await desk.fill("content", `Введення залишку ${tag}`);
		await desk.show_field("entries");
		await desk.add_row("entries");
		await desk.fill_cell("entries", 1, "debit_account", "Допоміжний рахунок", { link: true });
		await desk.fill_cell("entries", 1, "credit_account", "Власний капітал", { link: true });
		await desk.fill_cell("entries", 1, "amount", 500);
		await drop_empty(desk, "entries", "amount");
		expect(await desk.row_value("entries", 1, "debit_account")).toBe("00");
		expect(await desk.row_value("entries", 1, "credit_account")).toBe("50.1");
	});
	await test.step("проведення: сума проводок 500, проводка в управлінському обліку", async () => {
		name = await desk.write();
		await desk.post();
		const doc = await api.get_doc("Manual Operation", name);
		expect(doc.docstatus).toBe(1);
		expect(doc.total_amount, "сума проводок = Σ сум").toBe(500);
		expect(await F.management_entries(api, name)).toEqual([{ dr: "00", cr: "50.1", amount: 500 }]);
	});
	await test.step("регістри накопичення і бухоблік не змінюються (docs/фінанси/операція.md: «Інші регістри документ не пише»)", async () => {
		expect(await api.list("Ledger Entry", { filters: { registrar: name } }), "Бухгалтерський: проводок немає").toEqual([]);
		for (const register of ["Stock", "Cash Balance", "Supplier Settlements", "Customer Settlements", "Income Expense", "Financial Result"]) {
			expect(await api.list(register, { filters: own(name) }), register).toEqual([]);
		}
	});
	await test.step("ОСВ управлінська: рахунок 00 — оборот Дт 500, рахунок 50.1 — оборот Кт 500", async () => {
		const rows = await S.report(desk, "Trial Balance", { organization: org.name, period_from: today_month.from, period_to: today_month.to, subconto_levels: "0" });
		const row = (account) => rows.find((r) => r.account === account);
		expect([row("00")?.turnover_debit, row("00")?.turnover_credit]).toEqual([500, 0]);
		expect([row("50.1")?.turnover_debit, row("50.1")?.turnover_credit]).toEqual([0, 500]);
	});
	await test.step("перевірки: порожня таблиця проводок і ручні проводки по рахунку 80 відхиляються", async () => {
		const head = { doctype: "Manual Operation", organization: org.name, posting_date: F.period().today, content: `Перевірка ${tag}` };
		expect(await F.refused(api.submit({ ...head, entries: [] })), "«Не заповнено проводки»").toMatch(/проводки/);
		expect(await F.refused(api.submit({ ...head, entries: [{ debit_account: "00", credit_account: "80", amount: 10 }] })), "«Рахунок 80 змінює лише закриття місяця»").toMatch(/80/);
	});
	await test.step("скасування проведення: проводки документа видаляються", async () => {
		await api.call("frappe.client.cancel", { doctype: "Manual Operation", name });
		expect(await F.management_entries(api, name)).toEqual([]);
	});
});
