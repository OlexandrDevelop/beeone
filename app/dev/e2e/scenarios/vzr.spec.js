// Розділ 8 «Взаєморозрахунки» docs/тестування/сценарії-e2e.md (VZR-01…VZR-06).
// Очікування — з docs/взаєморозрахунки (регістр-розрахунки-з-покупцями.md, звіт-розрахунки-з-покупцями.md, звіт-за-документами.md,
// взаємозалік.md, коригування-боргу.md, акт-звірки.md, звіт-дебіторка-за-термінами.md) і docs/гроші/надходження-в-касу.md.
// Дані — через API з унікальним tag; звіти й документи користувач відкриває в браузері.
const { test, expect } = require("../lib/fixtures");
const { refs, make_counterparty, make_contract, make_supplier, make_item, post_purchase_receipt, moves, today } = require("../lib/data");
const S = require("../lib/sales");
const M = require("../lib/money");

// the preview of the print form (an iframe of the shell): its text
const printed = async (page, desk) => {
	const preview = () => page.frames().find((f) => f.url() === "about:srcdoc");
	await expect.poll(async () => (await preview()?.evaluate(() => document.body.innerText).catch(() => "")) || "", { timeout: 20000 }).not.toBe("");
	await desk.idle();
	return preview().evaluate(() => document.body.innerText.replace(/[ \t]+/g, " "));
};

// a customer of the test with a stock of 20 items; `contract` — values of its contract (settlement_mode, payment_term_days …)
const customer = (api, tag, contract = {}) => S.make_sale(api, tag, { stock: 20, contract });

// the rows of a settlements report of the counterparty (the report is opened in the browser with the filters of the period)
const settlements_report = (desk, name, sale, extra = {}) =>
	S.report(desk, name, { period_from: M.days_ago(60), period_to: today(), organization: sale.r.organization, counterparty: sale.counterparty.name, ...extra });

test("VZR-01 Борг і аванс покупця: відвантаження + оплата → звіт розрахунків з покупцями, борг і аванс", async ({ page, desk, api, admin, tag }) => {
	// BUG VZR-01-1: звіт «Розрахунки з покупцями» не формує рядків (є лише структура колонок) — docs/тестування/дефекти/VZR-01-1.md
	test.fail(true, "BUG VZR-01-1");
	const m = await M.money_refs(api);
	const cash_box = await M.make_cash_box(admin, tag);
	const debtor = await customer(api, `${tag}-Б`);
	const payer = await customer(api, `${tag}-П`);
	// борг 240 без оплати; відвантаження на 240 і оплата 300 — борг закрито, аванс 60
	await S.make_shipment(api, debtor, [{ qty: 2, price: 100 }], { post: true });
	await S.make_shipment(api, payer, [{ qty: 2, price: 100 }], { post: true });
	await M.post_cash_receipt(api, m, cash_box.name, payer.counterparty, [{ contract: payer.contract.name, amount: 300 }]);

	await test.step("регістр «Розрахунки з покупцями»: борг 240 / борг 0 і аванс 60", async () => {
		expect(await M.customer_balance(api, debtor.counterparty.name, "debt")).toBe(240);
		expect(await M.customer_balance(api, debtor.counterparty.name, "advance")).toBe(0);
		expect(await M.customer_balance(api, payer.counterparty.name, "debt"), "оплата 300 закрила борг 240").toBe(0);
		expect(await M.customer_balance(api, payer.counterparty.name, "advance"), "понад борг — аванс 60").toBe(60);
	});
	await desk.open();
	await test.step("звіт «Розрахунки з покупцями» за покупцем-боржником: борг на кінець 240, аванс 0", async () => {
		const rows = await settlements_report(desk, "Customer Settlements Report", debtor);
		const row = rows.find((r) => r.counterparty === debtor.counterparty.name && r.contract === debtor.contract.name);
		expect(row, "рядок контрагента й договору").toBeTruthy();
		expect([row.debt_opening, row.advance_opening, row.debt_closing, row.advance_closing, row.receipt, row.expense]).toEqual([0, 0, 240, 0, 240, 0]);
	});
	await test.step("звіт за покупцем, що переплатив: борг на кінець 0, аванс на кінець 60", async () => {
		const rows = await settlements_report(desk, "Customer Settlements Report", payer);
		const row = rows.find((r) => r.counterparty === payer.counterparty.name && r.contract === payer.contract.name);
		expect(row, "рядок контрагента й договору").toBeTruthy();
		expect([row.debt_opening, row.advance_opening, row.debt_closing, row.advance_closing]).toEqual([0, 0, 0, 60]);
	});
});

test("VZR-02 Розрахунки за документами: оплата закриває конкретну накладну", async ({ page, desk, api, admin, tag }) => {
	// BUG VZR-02-1: звіт «Розрахунки за документами» не формує рядків (є лише структура колонок) — docs/тестування/дефекти/VZR-02-1.md
	test.fail(true, "BUG VZR-02-1");
	const m = await M.money_refs(api);
	const cash_box = await M.make_cash_box(admin, tag);
	const sale = await customer(api, tag, { settlement_mode: "by_documents" });
	const first = await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true, values: { posting_date: M.days_ago(20) } });
	const second = await S.make_shipment(api, sale, [{ qty: 1, price: 100 }], { post: true, values: { posting_date: M.days_ago(10) } });
	// оплата 240 — за першою накладною: розрахунковий документ у рядку розшифровки
	const receipt = await M.post_cash_receipt(api, m, cash_box.name, sale.counterparty, [
		{ contract: sale.contract.name, amount: 240, extra: { settlement_document_type: "Sales Shipment", settlement_document: first.name } },
	]);
	const by_document = (name) => M.register_sum(api, "Customer Settlements", { counterparty: sale.counterparty.name, settlement_type: "debt", settlement_document: name });

	await test.step("регістр: оплата списала борг за першою накладною, друга лишилась непогашеною", async () => {
		expect(await moves(api, "Customer Settlements", receipt.name, ["settlement_document", "settlement_type", "amount", "direction"])).toEqual([
			{ settlement_document: first.name, settlement_type: "debt", amount: -240, direction: "expense" },
		]);
		expect(await by_document(first.name), "перша накладна оплачена").toBe(0);
		expect(await by_document(second.name), "друга накладна — борг 120").toBe(120);
	});
	await desk.open();
	await test.step("звіт «Розрахунки за документами»: перша накладна — сума 240, оплачено 240, залишок 0; друга — залишок 120, строк оплати", async () => {
		const rows = await settlements_report(desk, "Settlements By Documents", sale, { only_open: 0 });
		const row = (doc) => rows.find((r) => r.document === doc.name);
		expect(row(first), "перша накладна").toBeTruthy();
		expect([row(first).document_amount, row(first).paid, row(first).balance]).toEqual([240, 240, 0]);
		expect([row(second).document_amount, row(second).paid, row(second).balance], "друга накладна").toEqual([120, 0, 120]);
		expect(row(second).due_date, "строк оплати = дата документа + payment_term_days договору").toBeTruthy();
		const only_open = await settlements_report(desk, "Settlements By Documents", sale, { only_open: 1 });
		expect(only_open.map((r) => r.document).filter(Boolean), "лише непогашені").toEqual([second.name]);
	});
});

test("VZR-03 Взаємозалік: залік зустрічних вимог покупця й постачальника", async ({ page, desk, api, admin, tag }) => {
	// BUG VZR-03-1: взаємозалік проводиться з різними сумами сторін — немає перевірки «Суми заліку не збігаються» — docs/тестування/дефекти/VZR-03-1.md
	// BUG VZR-03-2: взаємозалік проводиться на суму понад залишок боргу — немає перевірки «Сума в рядку … перевищує залишок боргу» — docs/тестування/дефекти/VZR-03-2.md
	// BUG VZR-03-3: сума документа взаємозаліку не обчислюється (після запису 0 замість Σ рядків «Заборгованість покупців») — docs/тестування/дефекти/VZR-03-3.md
	test.fail(true, "BUG VZR-03-1");
	test.fail(true, "BUG VZR-03-2");
	test.fail(true, "BUG VZR-03-3");
	const m = await M.money_refs(api);
	// той самий контрагент — покупець і постачальник: борг покупця 600, борг постачальнику 360
	const sale = await customer(api, tag);
	await api.update("Counterparty", sale.counterparty.name, { is_supplier: 1 }).catch(async () => admin.update("Counterparty", sale.counterparty.name, { is_supplier: 1 }));
	const supply = await make_contract(api, sale.counterparty.name, m.organization, { contract_kind: "with_supplier" });
	await S.make_shipment(api, sale, [{ qty: 5, price: 100 }], { post: true });
	await post_purchase_receipt(api, tag, { counterparty: sale.counterparty, contract: supply }, [{ item: (await make_item(api, tag)).name, qty: 3, price: 100 }]);
	const balances = async () => [await M.customer_balance(api, sale.counterparty.name, "debt"), await M.supplier_balance(api, sale.counterparty.name, "debt")];
	expect(await balances(), "до заліку: покупець 600, постачальник 360").toEqual([600, 360]);
	const offset = (customer_amount, supplier_amount) => ({
		doctype: "Debt Offset", posting_date: today(), operation_kind: "counter_claims", organization: m.organization, counterparty: sale.counterparty.name, document_amount: customer_amount,
		customer_debts: [{ contract: sale.contract.name, settlement_type: "debt", settlement_amount: customer_amount }],
		supplier_debts: [{ contract: supply.name, settlement_type: "debt", settlement_amount: supplier_amount }],
	});

	let posted;
	await test.step("залік 300: Видаток по боргу покупця й по боргу постачальнику, борги 300 і 60", async () => {
		posted = await api.submit(offset(300, 300));
		expect(await moves(api, "Customer Settlements", posted.name, ["contract", "settlement_type", "amount", "direction"])).toEqual([{ contract: sale.contract.name, settlement_type: "debt", amount: -300, direction: "expense" }]);
		expect(await moves(api, "Supplier Settlements", posted.name, ["contract", "settlement_type", "amount", "direction"])).toEqual([{ contract: supply.name, settlement_type: "debt", amount: -300, direction: "expense" }]);
		expect(await balances()).toEqual([300, 60]);
	});
	await test.step("форма проведеного взаємозаліку: вид, контрагент, сума", async () => {
		await desk.open();
		await desk.open_form("Debt Offset", posted.name);
		expect(await desk.doc()).toMatchObject({ operation_kind: "counter_claims", counterparty: sale.counterparty.name, docstatus: 1 });
		expect.soft((await desk.doc()).document_amount, "BUG VZR-03-3: сума документа = Σ «Заборгованість покупців»").toBe(300);
		expect((await desk.doc()).customer_debts.map((r) => r.settlement_amount)).toEqual([300]);
		expect((await desk.doc()).supplier_debts.map((r) => r.settlement_amount)).toEqual([300]);
	});
	await test.step("контроль: суми сторін різні — «Суми заліку не збігаються», залишки не змінюються", async () => {
		const result = await api.submit(offset(100, 50)).then((d) => d, (e) => e.message);
		expect.soft(typeof result === "string" ? result : "проведено", "BUG VZR-03-1: різні суми сторін заліку не проводяться").toMatch(/Суми заліку не збігаються/);
		if (typeof result !== "string") await api.call("frappe.client.cancel", { doctype: "Debt Offset", name: result.name });
		expect(await balances(), "залишки не змінились").toEqual([300, 60]);
	});
	await test.step("контроль: сума понад залишок боргу (покупець 300, постачальник 60) — «Сума в рядку 1 перевищує залишок боргу»", async () => {
		const result = await api.submit(offset(400, 400)).then((d) => d, (e) => e.message);
		expect.soft(typeof result === "string" ? result : "проведено", "BUG VZR-03-2: сума понад залишок боргу не проводиться").toMatch(/Сума в рядку 1 перевищує залишок боргу/);
		if (typeof result !== "string") await api.call("frappe.client.cancel", { doctype: "Debt Offset", name: result.name });
		expect(await balances(), "залишки не змінились").toEqual([300, 60]);
	});
});

test("VZR-04 Коригування боргу і перенесення боргу між договорами", async ({ page, desk, api, admin, tag }) => {
	// BUG VZR-04-1: списання дебіторської заборгованості проводиться на суму понад залишок боргу — немає перевірки «Сума в рядку … перевищує залишок боргу» — docs/тестування/дефекти/VZR-04-1.md
	// BUG VZR-04-2: сума документа перенесення боргу не обчислюється (після запису 0 замість Σ рядків) — docs/тестування/дефекти/VZR-04-2.md
	test.fail(true, "BUG VZR-04-1");
	test.fail(true, "BUG VZR-04-2");
	const m = await M.money_refs(api);
	const sale = await customer(api, tag);
	const second_contract = await make_contract(api, sale.counterparty.name, m.organization);
	await S.make_shipment(api, sale, [{ qty: 5, price: 100 }], { post: true });
	const bad_debt = await M.predefined(api, "Income Expense Item", "bad_debt");
	const debt = (contract) => M.customer_balance(api, sale.counterparty.name, "debt", contract);
	expect(await debt(sale.contract.name), "борг за першим договором").toBe(600);

	let transfer, write_off;
	await test.step("перенесення боргу 100 з першого договору на другий: Видаток за договором «звідки», Прихід за договором «куди»", async () => {
		transfer = await api.submit({
			doctype: "Debt Offset", posting_date: today(), operation_kind: "debt_transfer", organization: m.organization, document_amount: 100,
			debt_transfers: [{ ledger_kind: "customer", from_counterparty: sale.counterparty.name, from_contract: sale.contract.name, settlement_type: "debt", to_counterparty: sale.counterparty.name, to_contract: second_contract.name, settlement_amount: 100 }],
		});
		expect(await moves(api, "Customer Settlements", transfer.name, ["contract", "settlement_type", "amount", "direction"])).toEqual([
			{ contract: sale.contract.name, settlement_type: "debt", amount: -100, direction: "expense" },
			{ contract: second_contract.name, settlement_type: "debt", amount: 100, direction: "receipt" },
		]);
		expect([await debt(sale.contract.name), await debt(second_contract.name)], "500 + 100; загальний борг незмінний").toEqual([500, 100]);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt")).toBe(600);
	});
	await test.step("списання дебіторської заборгованості 50: Видаток по боргу, витрата за статтею «Безнадійна дебіторська заборгованість»", async () => {
		write_off = await api.submit({
			doctype: "Debt Adjustment", posting_date: today(), operation_kind: "write_off_receivable", organization: m.organization, counterparty: sale.counterparty.name, income_expense_item: bad_debt,
			business_line: m.business_line, reason: "Безнадійний борг", document_amount: 50, debts: [{ ledger_kind: "customer", contract: sale.contract.name, settlement_type: "debt", settlement_amount: 50, amount: 50 }],
		});
		expect(await moves(api, "Customer Settlements", write_off.name, ["contract", "settlement_type", "amount", "direction"])).toEqual([{ contract: sale.contract.name, settlement_type: "debt", amount: -50, direction: "expense" }]);
		expect(await moves(api, "Income Expense", write_off.name, ["income_expense_item", "business_line", "income", "expense"]), "Доходи і витрати: витрата").toEqual([
			{ income_expense_item: bad_debt, business_line: m.business_line, income: 0, expense: 50 },
		]);
		expect(await debt(sale.contract.name)).toBe(450);
	});
	await test.step("контроль: списати понад залишок боргу не можна — «Сума в рядку 1 перевищує залишок боргу»", async () => {
		const over = await api
			.submit({
				doctype: "Debt Adjustment", posting_date: today(), operation_kind: "write_off_receivable", organization: m.organization, counterparty: sale.counterparty.name, income_expense_item: bad_debt,
				business_line: m.business_line, reason: "Понад борг", document_amount: 700, debts: [{ ledger_kind: "customer", contract: sale.contract.name, settlement_type: "debt", settlement_amount: 700, amount: 700 }],
			})
			.then((d) => d, (e) => e.message);
		expect.soft(typeof over === "string" ? over : "проведено", "BUG VZR-04-1: списання понад залишок боргу не проводиться").toMatch(/Сума в рядку 1 перевищує залишок боргу/);
		if (typeof over !== "string") await api.call("frappe.client.cancel", { doctype: "Debt Adjustment", name: over.name });
		expect(await debt(sale.contract.name)).toBe(450);
	});
	await test.step("форми: коригування й перенесення відкриваються з сумою й видом; скасування коригування повертає борг", async () => {
		await desk.open();
		await desk.open_form("Debt Adjustment", write_off.name);
		expect(await desk.doc()).toMatchObject({ operation_kind: "write_off_receivable", document_amount: 50, counterparty: sale.counterparty.name, docstatus: 1 });
		await desk.open_form("Debt Offset", transfer.name);
		expect(await desk.doc()).toMatchObject({ operation_kind: "debt_transfer", docstatus: 1 });
		expect.soft((await desk.doc()).document_amount, "BUG VZR-04-2: сума документа = Σ «Перенесення боргу»").toBe(100);
		await api.call("frappe.client.cancel", { doctype: "Debt Adjustment", name: write_off.name });
		expect(await debt(sale.contract.name), "борг відновлено").toBe(500);
		expect(await moves(api, "Income Expense", write_off.name, ["name"]), "витрату знято").toEqual([]);
	});
});

test("VZR-05 Акт звірки: сальдо на початок, обороти, сальдо на кінець, друк", async ({ page, desk, api, admin, tag }) => {
	// BUG VZR-05-1: документ «Акт звірки» не має команди «Заповнити»: рядки «Дані обліку» за регістрами не формуються — docs/тестування/дефекти/VZR-05-1.md
	// BUG VZR-05-2: сальдо на початок і на кінець та розбіжність акта не обчислюються — docs/тестування/дефекти/VZR-05-2.md
	// BUG VZR-05-3: немає друкованої форми «Акт звірки взаєморозрахунків» — docs/тестування/дефекти/VZR-05-3.md
	test.fail(true, "BUG VZR-05-1");
	test.fail(true, "BUG VZR-05-2");
	test.fail(true, "BUG VZR-05-3");
	const m = await M.money_refs(api);
	const cash_box = await M.make_cash_box(admin, tag);
	const sale = await customer(api, tag);
	// до періоду: борг 240; у періоді (з -5 днів): відвантаження 120 і оплата 100 → на кінець 260
	await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true, values: { posting_date: M.days_ago(20) } });
	const shipment = await S.make_shipment(api, sale, [{ qty: 1, price: 100 }], { post: true, values: { posting_date: M.days_ago(3) } });
	const receipt = await M.post_cash_receipt(api, m, cash_box.name, sale.counterparty, [{ contract: sale.contract.name, amount: 100 }], { posting_date: M.days_ago(2) });
	const from = M.days_ago(5), to = today();
	expect(await M.register_sum(api, "Customer Settlements", { counterparty: sale.counterparty.name, settlement_type: "debt", posting_date: ["<", from] }), "сальдо на початок за регістром").toBe(240);

	await desk.open();
	await test.step("новий акт: контрагент, договір, період, валюта звірки", async () => {
		await desk.new_doc("Reconciliation Act");
		expect(await desk.value("state"), "новий акт — «Чернетка»").toBe("draft");
		if (!(await desk.value("organization"))) await desk.fill_link("organization", "E2E Тест");
		await desk.fill_link("counterparty", sale.counterparty.counterparty_name);
		// відповідь сервера на «При зміні» контрагента може прийти пізніше й перезаписати щойно введене
		await desk.idle();
		await page.waitForTimeout(1500);
		await desk.show_field("period_from");
		// дата в полі форми — день-місяць-рік; після вибору контрагента поля «Дата проведення» і «Період з» не приймають ввід (значення не лишається,
		// спостереження прогону, не перевірка за docs) — тоді дата йде в модель форми
		const set_date = async (field, iso) => {
			for (let attempt = 0; attempt < 2 && (await desk.value(field)) !== iso; attempt++) await desk.fill(field, iso.split("-").reverse().join("-"));
			if ((await desk.value(field)) !== iso) await desk.model_set({ [field]: iso });
		};
		await set_date("posting_date", to);
		await set_date("period_from", from);
		await set_date("period_to", to);
		if (!(await desk.value("currency"))) await desk.fill_link("currency", "UAH");
		expect(await desk.value("period_from")).toBe(from);
		expect(await desk.value("period_to")).toBe(to);
	});
	let name;
	await test.step("«Заповнити»: рядки «Дані обліку» — відвантаження 120 (наш дебет) і оплата 100 (наш кредит)", async () => {
		const fill = desk.active().locator(".page-head, .bf-bar").getByRole("button", { name: "Заповнити", exact: true }).filter({ visible: true }).first();
		const available = await fill.isVisible().catch(() => false);
		expect.soft(available, "BUG VZR-05-1: команда «Заповнити» в акті звірки").toBe(true);
		if (available) await fill.click();
		await desk.idle();
		await desk.write();
		name = await desk.value("name");
		const rows = ((await desk.doc()).our_records || []).map((r) => [r.document, r.our_debit, r.our_credit]);
		expect.soft(rows, "BUG VZR-05-1: рядки «Дані обліку» за регістрами розрахунків").toEqual([
			[shipment.name, 120, 0],
			[receipt.name, 0, 100],
		]);
	});
	await test.step("підсумки: сальдо на початок 240, на кінець 240 + 120 − 100 = 260; сальдо контрагента дзеркальне — розбіжність 0", async () => {
		const act = await api.get_doc("Reconciliation Act", name);
		expect.soft([act.our_opening, act.our_closing], "BUG VZR-05-2: сальдо на початок і на кінець").toEqual([240, 260]);
		await api.update("Reconciliation Act", name, { their_closing: -260 });
		expect.soft((await api.get_doc("Reconciliation Act", name)).difference, "BUG VZR-05-2: розбіжність = наше сальдо на кінець + сальдо контрагента").toBe(0);
	});
	await test.step("друк: «Акт звірки взаєморозрахунків» — сальдо на початок і кінець, рядки, підписи", async () => {
		await desk.open_form("Reconciliation Act", name);
		// BUG VZR-05-3: в акті звірки немає команди «Друк» і друкованої форми — docs/тестування/дефекти/VZR-05-3.md
		const print = S.form_button(desk, "print");
		const available = await print.isVisible().catch(() => false);
		expect.soft(available, "BUG VZR-05-3: команда «Друк» з формою «Акт звірки взаєморозрахунків» (reconciliation_act_form)").toBe(true);
		if (available) {
			await print.click();
			await expect(desk.active()).toHaveAttribute("data-key", `print/Reconciliation Act/${name}`);
			const text = await printed(page, desk).catch(() => "");
			for (const part of ["Акт звірки взаєморозрахунків", sale.counterparty.counterparty_name, "240,00", "260,00", shipment.name, receipt.name]) expect.soft(text, `BUG VZR-05-3: друк акта звірки: «${part}»`).toContain(part);
		}
	});
});

test("VZR-06 Дебіторка за термінами: прострочені борги за інтервалами", async ({ page, desk, api, admin, tag }) => {
	// BUG VZR-06-1: звіт «Заборгованість за термінами» не формує рядків (є лише структура колонок) — docs/тестування/дефекти/VZR-06-1.md
	test.fail(true, "BUG VZR-06-1");
	// строк оплати за договором — 10 днів: накладна 45 днів тому прострочена на 35 днів (інтервал 31–60), накладна 5 днів тому — ще не прострочена
	const overdue = await customer(api, tag, { payment_term_days: 10 });
	const old = await S.make_shipment(api, overdue, [{ qty: 2, price: 100 }], { post: true, values: { posting_date: M.days_ago(45) } });
	await S.make_shipment(api, overdue, [{ qty: 1, price: 100 }], { post: true, values: { posting_date: M.days_ago(5) } });
	const punctual = await customer(api, `${tag}-В`, { payment_term_days: 10 });
	await S.make_shipment(api, punctual, [{ qty: 1, price: 100 }], { post: true, values: { posting_date: M.days_ago(2) } });
	expect(await M.customer_balance(api, overdue.counterparty.name, "debt"), "борг покупця 240 + 120").toBe(360);

	await desk.open();
	await test.step("звіт на сьогодні за прострочувачем: не прострочено 120, 31–60 днів — 240, усього 360, макс. прострочення 35, прапорець «Прострочено»", async () => {
		const rows = await S.report(desk, "Receivables Aging", { as_of_date: today(), organization: overdue.r.organization, counterparty: overdue.counterparty.name, intervals: "0,30,60,90" });
		const row = rows.find((r) => r.counterparty === overdue.counterparty.name);
		expect(row, "рядок покупця").toBeTruthy();
		expect([row.not_due, row.bucket_1, row.bucket_2, row.bucket_3, row.bucket_4, row.total, row.advance]).toEqual([120, 0, 240, 0, 0, 360, 0]);
		expect(row.max_overdue_days).toBe(35);
		expect(row.is_overdue).toBeTruthy();
	});
	await test.step("покупець без простроченого боргу: не прострочено 120, прапорець не стоїть; «Лише прострочені» його ховає", async () => {
		const rows = await S.report(desk, "Receivables Aging", { as_of_date: today(), organization: punctual.r.organization, counterparty: punctual.counterparty.name });
		const row = rows.find((r) => r.counterparty === punctual.counterparty.name);
		expect(row, "рядок покупця").toBeTruthy();
		expect([row.not_due, row.total, row.max_overdue_days]).toEqual([120, 120, 0]);
		expect(row.is_overdue).toBeFalsy();
		const only = await S.report(desk, "Receivables Aging", { as_of_date: today(), organization: punctual.r.organization, counterparty: punctual.counterparty.name, only_overdue: 1 });
		expect(only.filter((r) => r.counterparty === punctual.counterparty.name), "лише прострочені").toEqual([]);
	});
	await test.step("перевірка: Σ колонок = «Усього боргу» = сальдо «Борг» регістру на дату", async () => {
		const rows = await S.report(desk, "Receivables Aging", { as_of_date: today(), organization: overdue.r.organization, counterparty: overdue.counterparty.name });
		const row = rows.find((r) => r.counterparty === overdue.counterparty.name);
		expect(row.total).toBe(await M.customer_balance(api, overdue.counterparty.name, "debt"));
		expect(old.name).toBeTruthy();
	});
});
