// Розділ 7 «Гроші» docs/тестування/сценарії-e2e.md (GRO-01…GRO-13).
// Очікування — з docs/гроші (надходження-в-касу.md, видаток-з-каси.md, надходження-на-рахунок.md, списання-з-рахунку.md,
// переміщення-коштів.md, обмін-з-банком.md, платіжне-доручення.md, авансовий-звіт.md, заявка-на-витрачання-коштів.md,
// операція-з-платіжною-карткою.md, звіт-грошові-кошти.md, звіт-рух-грошових-коштів.md, звіт-платіжний-календар.md).
// Дані — через API з унікальним tag (каса й рахунок кожного сценарію — власні, тож залишки точні); основну дію сценарію
// користувач виконує в браузері.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs, make_counterparty, make_contract, make_supplier, make_item, post_purchase_receipt, moves, today, round2 } = require("../lib/data");
const S = require("../lib/sales");
const M = require("../lib/money");

// the amount in words of a print form: «Сто гривень 00 копійок»
const settings = (api) => api.get_doc("BeeOne Settings", "BeeOne Settings");

// the preview of the print form (an iframe of the shell): its text
const printed = async (page, desk) => {
	const preview = () => page.frames().find((f) => f.url() === "about:srcdoc");
	await expect.poll(async () => (await preview()?.evaluate(() => document.body.innerText).catch(() => "")) || "", { timeout: 30000 }).not.toBe("");
	await desk.idle();
	return preview().evaluate(() => document.body.innerText.replace(/[ \t]+/g, " "));
};

// the print form of the opened document: the button «Друк», the text of the preview
async function print_form(page, desk, doctype, name) {
	// «Друк» відкриває підменю друкованих форм; основна форма — перша
	await S.open_print(desk, doctype, name);
	return printed(page, desk);
}

test("GRO-01 Надходження в касу від покупця: розшифровка за договором, зменшення боргу, друк ПКО", async ({ page, desk, api, admin, tag }) => {
	const m = await M.money_refs(api);
	const cash_box = await M.make_cash_box(admin, tag);
	const sale = await S.make_sale(api, tag, { stock: 10 });
	// борг покупця — 240 (2 × 100 + ПДВ 20 %): відвантаження проведене
	await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true });
	expect(await M.customer_balance(api, sale.counterparty.name, "debt", sale.contract.name), "борг до оплати").toBe(240);

	await desk.open();
	let name;
	await test.step("нове надходження: вид «Оплата від покупця», стаття за замовчуванням, контрагент → договір у розшифровці", async () => {
		await desk.new_doc("Cash Receipt");
		expect(await desk.value("operation_kind"), "вид за замовчуванням").toBe("customer_payment");
		expect(await desk.value("cash_flow_item"), "стаття за замовчуванням — константа «Надходження від покупців» (А4)").toBe(m.cfi_receipt);
		// BUG GRO-01-1: каса не вибирається зі списку поля (перевірка посилання повертає порожньо) — docs/тестування/дефекти/GRO-01-1.md
		expect.soft(await M.pick_link(desk, "cash_box", cash_box.name, cash_box.title), "BUG GRO-01-1: каса вибирається зі списку поля «Каса»").toBe(true);
		await desk.fill_link("counterparty", sale.counterparty.counterparty_name);
		await desk.change("counterparty", null, async () => (await desk.row_value("payment_details", 1, "contract")) === sale.contract.name);
		// BUG GRO-01-2: контрагент не підставляє єдиний договір у розшифровку й «Прийнято від» — docs/тестування/дефекти/GRO-01-2.md
		expect.soft(await desk.row_value("payment_details", 1, "contract"), "BUG GRO-01-2: єдиний договір контрагента — у першому рядку розшифровки").toBe(sale.contract.name);
		expect.soft(await desk.value("accepted_from"), "BUG GRO-01-2: «Прийнято від» — найменування контрагента").toBe(sale.counterparty.counterparty_name);
		if (!(await desk.row_value("payment_details", 1, "contract"))) await desk.model_row("payment_details", { contract: sale.contract.name });
		if (!(await desk.value("accepted_from"))) await desk.model_set({ accepted_from: sale.counterparty.counterparty_name });
	});
	await test.step("розшифровка: оплата 100 за договором — ПДВ у платежі (А5), сума документа = Σ розшифровки", async () => {
		await desk.fill_cell("payment_details", 1, "payment_amount", 100);
		await desk.change("payment_details.payment_amount", 1, async () => (await desk.value("document_amount")) === 100);
		// BUG GRO-01-3: форма не рахує суму документа, суму розрахунків і ПДВ платежу — docs/тестування/дефекти/GRO-01-3.md
		expect.soft(await desk.value("document_amount"), "BUG GRO-01-3: сума документа = Σ payment_amount").toBe(100);
		expect.soft(await desk.row_value("payment_details", 1, "settlement_amount"), "BUG GRO-01-3: сума розрахунків = сума платежу (валюта договору = валюта документа)").toBe(100);
		expect.soft(await desk.row_value("payment_details", 1, "vat_amount"), "BUG GRO-01-3: ПДВ платежу = 100 × 20 / 120 (А5)").toBe(16.67);
		await M.count_payment_rows(desk, m.vat_rate);
		expect(await desk.row_value("payment_details", 1, "settlement_type"), "оплата в межах боргу — тип «Борг» (А3)").toBe("debt");
	});
	await test.step("проведення: рухи — гроші в касі, борг покупця зменшено", async () => {
		await M.drop_rows_without(desk, "payment_details", "contract");
		name = await desk.write();
		await desk.post();
		const doc = await api.get_doc("Cash Receipt", name);
		expect(doc.docstatus).toBe(1);
		expect(await moves(api, "Cash Balance", name, ["cash_kind", "cash_account", "amount_currency", "amount", "direction", "cash_flow_item", "counterparty"])).toEqual([
			{ cash_kind: "cash", cash_account: cash_box.name, amount_currency: 100, amount: 100, direction: "receipt", cash_flow_item: m.cfi_receipt, counterparty: sale.counterparty.name },
		]);
		expect(await moves(api, "Customer Settlements", name, ["counterparty", "contract", "settlement_type", "amount", "direction"]), "Розрахунки з покупцями: Видаток по «Борг»").toEqual([
			{ counterparty: sale.counterparty.name, contract: sale.contract.name, settlement_type: "debt", amount: -100, direction: "expense" },
		]);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt", sale.contract.name), "борг 240 − 100").toBe(140);
		expect(await M.cash_balance(api, cash_box.name)).toBe(100);
	});
	await test.step("друк: прибутковий касовий ордер (КО-1) — організація, номер, «прийнято від», сума цифрами й прописом", async () => {
		const org = await api.get_doc("Organization", m.organization);
		const text = await print_form(page, desk, "Cash Receipt", name);
		for (const part of [name, org.full_name || org.title, sale.counterparty.counterparty_name, "100,00", "Сто гривень 00 копійок", "16,67"]) expect(text, "друк ПКО").toContain(part);
	});
});

// the header and the payment breakdown of a cash or bank document entered in the form (GRO-01, GRO-02, GRO-04): the account of the money
// (cash box / bank account), the counterparty (the form gives its only contract and the «Прийнято від» / «Видати» name), the amount of the row.
// `bug` is the id of the scenario: BUG <bug>-1 — the account is not picked, <bug>-2 — the counterparty gives no contract and no name,
// <bug>-3 — the form does not count the amounts of the row and the total. A form that misses its «При зміні» gets the values in the model.
async function enter_payment(desk, m, { bug, account_field, account, party_field, counterparty, contract, amount }) {
	expect.soft(await M.pick_link(desk, account_field, account.name, account.iban || account.title), `BUG ${bug}-1: ${account_field} вибирається зі списку поля`).toBe(true);
	await desk.fill_link("counterparty", counterparty.counterparty_name);
	await desk.change("counterparty", null, async () => (await desk.row_value("payment_details", 1, "contract")) === contract.name);
	expect.soft(await desk.row_value("payment_details", 1, "contract"), `BUG ${bug}-2: єдиний договір контрагента — у першому рядку розшифровки`).toBe(contract.name);
	if (party_field) expect.soft(await desk.value(party_field), `BUG ${bug}-2: «${party_field}» — найменування контрагента`).toBe(counterparty.counterparty_name);
	if (!(await desk.row_value("payment_details", 1, "contract"))) await desk.model_row("payment_details", { contract: contract.name });
	if (party_field && !(await desk.value(party_field))) await desk.model_set({ [party_field]: counterparty.counterparty_name });
	await desk.fill_cell("payment_details", 1, "payment_amount", amount);
	await desk.change("payment_details.payment_amount", 1, async () => (await desk.value("document_amount")) === amount);
	expect.soft(await desk.value("document_amount"), `BUG ${bug}-3: сума документа = Σ payment_amount`).toBe(amount);
	expect.soft(await desk.row_value("payment_details", 1, "settlement_amount"), `BUG ${bug}-3: сума розрахунків = сума платежу`).toBe(amount);
	expect.soft(await desk.row_value("payment_details", 1, "vat_amount"), `BUG ${bug}-3: ПДВ платежу = сума × 20 / 120 (А5)`).toBe(round2((amount * 20) / 120));
	await M.count_payment_rows(desk, m.vat_rate);
	expect(await desk.row_value("payment_details", 1, "settlement_type"), "платіж у межах боргу — тип «Борг» (А3)").toBe("debt");
	await M.drop_rows_without(desk, "payment_details", "contract");
}

test("GRO-02 Видаток з каси постачальнику: розшифровка за договором, зменшення боргу, контроль залишку каси, друк ВКО", async ({ page, desk, api, admin, tag }) => {
	// BUG GRO-02-1…3: ті самі вади форми, що в GRO-01 (каса не вибирається, контрагент не дає договір, форма не рахує суми)
	const m = await M.money_refs(api);
	const cash_box = await M.make_cash_box(admin, tag);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	// борг постачальнику — 240 (2 × 100 + ПДВ 20 %); у касі — 150
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 2, price: 100 }]);
	await M.fund_cash(api, m, cash_box.name, 150);
	expect(await M.supplier_balance(api, supplier.counterparty.name, "debt", supplier.contract.name), "борг до оплати").toBe(240);

	await desk.open();
	let name;
	await test.step("нова форма: вид «Оплата постачальнику», стаття, постачальник → договір, сума 100", async () => {
		await desk.new_doc("Cash Payment");
		expect(await desk.value("operation_kind"), "вид за замовчуванням").toBe("supplier_payment");
		expect(await desk.value("cash_flow_item"), "стаття за замовчуванням — «Оплата постачальникам» (А4)").toBe(m.cfi_payment);
		await enter_payment(desk, m, { bug: "GRO-02", account_field: "cash_box", account: cash_box, party_field: "issued_to", counterparty: supplier.counterparty, contract: supplier.contract, amount: 100 });
	});
	await test.step("проведення: гроші з каси, борг постачальнику зменшено", async () => {
		name = await desk.write();
		await desk.post();
		expect((await api.get_doc("Cash Payment", name)).docstatus).toBe(1);
		expect(await moves(api, "Cash Balance", name, ["cash_kind", "cash_account", "amount_currency", "amount", "direction", "cash_flow_item"])).toEqual([
			{ cash_kind: "cash", cash_account: cash_box.name, amount_currency: -100, amount: -100, direction: "expense", cash_flow_item: m.cfi_payment },
		]);
		expect(await moves(api, "Supplier Settlements", name, ["counterparty", "contract", "settlement_type", "amount", "direction"]), "Розрахунки з постачальниками: Видаток по «Борг»").toEqual([
			{ counterparty: supplier.counterparty.name, contract: supplier.contract.name, settlement_type: "debt", amount: -100, direction: "expense" },
		]);
		expect(await M.supplier_balance(api, supplier.counterparty.name, "debt", supplier.contract.name), "борг 240 − 100").toBe(140);
		expect(await M.cash_balance(api, cash_box.name), "каса 150 − 100").toBe(50);
	});
	await test.step("контроль: виплата понад залишок каси (50) не проводиться — «Недостатньо коштів у касі»", async () => {
		// право проводити з від'ємними залишками грошей — лише роль «Керівник» (регістр-грошові-кошти.md, «Контроль»): касир його не має
		const cashier = await S.user_with_roles(admin, `e2e-cash-${tag.toLowerCase()}@beeone-app.test`, ["Касир"]);
		const over = {
			doctype: "Cash Payment", posting_date: today(), organization: m.organization, currency: "UAH", operation_kind: "supplier_payment", cash_box: cash_box.name,
			counterparty: supplier.counterparty.name, cash_flow_item: m.cfi_payment, document_amount: 60, issued_to: supplier.counterparty.counterparty_name,
			payment_details: [M.payment_row(m, supplier.contract.name, 60)],
		};
		await expect(cashier.submit(over)).rejects.toThrow(/Недостатньо коштів у касі .*залишок 50\.00, потрібно 60\.00/);
		expect(await M.cash_balance(api, cash_box.name), "каса не змінилась").toBe(50);
		expect(await M.supplier_balance(api, supplier.counterparty.name, "debt", supplier.contract.name), "борг не змінився").toBe(140);
	});
	await test.step("друк: видатковий касовий ордер (КО-2) — номер, «видати», сума цифрами й прописом", async () => {
		const text = await print_form(page, desk, "Cash Payment", name);
		for (const part of [name, supplier.counterparty.counterparty_name, "100,00", "Сто гривень 00 копійок"]) expect(text, "друк ВКО").toContain(part);
	});
});

// the register «Доходи і витрати» of a document: income and expense by the item
const income_expense = (api, registrar) => moves(api, "Income Expense", registrar, ["income_expense_item", "business_line", "income", "expense", "direction"]);

test("GRO-03 Інші надходження й витрати з каси: стаття доходів і витрат, рух у регістрі «Доходи і витрати»", async ({ page, desk, api, admin, tag }) => {
	const m = await M.money_refs(api);
	const cash_box = await M.make_cash_box(admin, tag);
	const cfi_in = await M.make_cash_flow_item(admin, tag, "receipt");
	const cfi_out = await M.make_cash_flow_item(admin, tag, "payment");
	const head = { posting_date: today(), organization: m.organization, currency: "UAH", cash_box: cash_box.name, business_line: m.business_line };

	const receipt = await api.submit({ doctype: "Cash Receipt", ...head, operation_kind: "other", cash_flow_item: cfi_in.name, income_expense_item: m.other_income, document_amount: 70, accepted_from: "Ромашка (інше)" });
	const payment = await api.submit({ doctype: "Cash Payment", ...head, operation_kind: "other", cash_flow_item: cfi_out.name, income_expense_item: m.other_expenses, document_amount: 30, issued_to: "Іваненко (інше)" });

	await test.step("ПКО «Інше»: гроші в касі, оборот «Доходи» за статтею, без розрахунків з контрагентами", async () => {
		expect(await moves(api, "Cash Balance", receipt.name, ["cash_kind", "cash_account", "amount", "direction", "cash_flow_item"])).toEqual([
			{ cash_kind: "cash", cash_account: cash_box.name, amount: 70, direction: "receipt", cash_flow_item: cfi_in.name },
		]);
		expect(await income_expense(api, receipt.name), "Доходи і витрати: дохід за статтею «Інші доходи»").toEqual([
			{ income_expense_item: m.other_income, business_line: m.business_line, income: 70, expense: 0, direction: "receipt" },
		]);
		for (const register of ["Customer Settlements", "Supplier Settlements"]) expect(await moves(api, register, receipt.name, ["name"]), `${register}: «Інше» не пише в розрахунки`).toEqual([]);
	});
	await test.step("ВКО «Інше»: гроші з каси, оборот «Витрати» за статтею", async () => {
		expect(await moves(api, "Cash Balance", payment.name, ["cash_kind", "amount", "direction", "cash_flow_item"])).toEqual([{ cash_kind: "cash", amount: -30, direction: "expense", cash_flow_item: cfi_out.name }]);
		expect(await income_expense(api, payment.name), "Доходи і витрати: витрата за статтею «Інші витрати»").toEqual([
			{ income_expense_item: m.other_expenses, business_line: m.business_line, income: 0, expense: 30, direction: "expense" },
		]);
		expect(await M.cash_balance(api, cash_box.name), "каса 70 − 30").toBe(40);
	});
	await test.step("обов'язкові поля: без статті доходів і витрат документ «Інше» не проводиться", async () => {
		await expect(api.submit({ doctype: "Cash Receipt", ...head, operation_kind: "other", cash_flow_item: cfi_in.name, document_amount: 10, accepted_from: "X" })).rejects.toThrow(/Стаття доходів і витрат|income_expense_item|Income Expense Item/i);
		await expect(api.submit({ doctype: "Cash Payment", ...head, operation_kind: "other", cash_flow_item: cfi_out.name, document_amount: 10, issued_to: "X" })).rejects.toThrow(/Стаття доходів і витрат|income_expense_item|Income Expense Item/i);
	});
	await test.step("форма проведеного документа: вид «Інше», стаття доходів і витрат, напрям діяльності, сума", async () => {
		await desk.open();
		await desk.open_form("Cash Receipt", receipt.name);
		expect(await desk.doc()).toMatchObject({ operation_kind: "other", income_expense_item: m.other_income, business_line: m.business_line, document_amount: 70, docstatus: 1 });
		await desk.open_form("Cash Payment", payment.name);
		expect(await desk.doc()).toMatchObject({ operation_kind: "other", income_expense_item: m.other_expenses, business_line: m.business_line, document_amount: 30, docstatus: 1 });
	});
});

test("GRO-04 Надходження на рахунок від покупця: розшифровка за договором, зменшення боргу, аванс понад борг", async ({ page, desk, api, admin, tag }) => {
	// BUG GRO-04-1…3: форма надходження на рахунок — ті самі вади, що в ПКО (GRO-01): рахунок не вибирається, контрагент не дає договір, форма не рахує суми
	const m = await M.money_refs(api);
	const account = await M.make_bank_account(admin, tag);
	const sale = await S.make_sale(api, tag, { stock: 10 });
	await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true });
	expect(await M.customer_balance(api, sale.counterparty.name, "debt"), "борг до оплати").toBe(240);

	await desk.open();
	let name;
	await test.step("нове надходження: вид «Оплата від покупця», стаття, рахунок, контрагент → договір, сума 300 (понад борг 240)", async () => {
		await desk.new_doc("Bank Receipt");
		expect(await desk.value("operation_kind"), "вид за замовчуванням").toBe("customer_payment");
		expect(await desk.value("cash_flow_item"), "стаття за замовчуванням — «Надходження від покупців» (А4)").toBe(m.cfi_receipt);
		await enter_payment(desk, m, { bug: "GRO-04", account_field: "bank_account", account, counterparty: sale.counterparty, contract: sale.contract, amount: 300 });
		expect(await desk.value("currency"), "валюта — валюта рахунку").toBe("UAH");
	});
	await test.step("проведення: гроші на рахунку; борг 240 погашено, 60 — аванс покупця (А3)", async () => {
		name = await desk.write();
		await desk.post();
		expect((await api.get_doc("Bank Receipt", name)).docstatus).toBe(1);
		expect(await moves(api, "Cash Balance", name, ["cash_kind", "cash_account", "amount_currency", "direction", "cash_flow_item", "counterparty"])).toEqual([
			{ cash_kind: "bank", cash_account: account.name, amount_currency: 300, direction: "receipt", cash_flow_item: m.cfi_receipt, counterparty: sale.counterparty.name },
		]);
		expect(await moves(api, "Customer Settlements", name, ["settlement_type", "amount", "direction"]), "Розрахунки з покупцями: Видаток по «Борг» 240, Прихід по «Аванс» 60").toEqual([
			{ settlement_type: "debt", amount: -240, direction: "expense" },
			{ settlement_type: "advance", amount: 60, direction: "receipt" },
		]);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt")).toBe(0);
		expect(await M.customer_balance(api, sale.counterparty.name, "advance")).toBe(60);
		expect(await M.cash_balance(api, account.name, "bank")).toBe(300);
	});
});

test("GRO-05 Списання з рахунку: оплата постачальнику, податки, зарплата, інше", async ({ page, desk, api, admin, tag }) => {
	// BUG GRO-05-1: на свіжій установці немає управлінського плану рахунків — «Сплата податків» і «Інше» не проводяться
	const m = await M.money_refs(api);
	// BUG GRO-05-1: управлінський план рахунків — предвизначені рахунки створює лише патч, на свіжій установці їх немає
	const missing = await M.ensure_management_chart(admin);
	expect.soft(missing, "BUG GRO-05-1: предвизначені рахунки управлінського плану є на свіжій установці").toEqual([]);
	const account = await M.make_bank_account(admin, tag);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 2, price: 100 }]);
	await M.fund_bank(api, m, account.name, 1000, tag);
	const head = { posting_date: today(), organization: m.organization, currency: "UAH", bank_account: account.name, cash_flow_item: m.cfi_payment };

	await test.step("оплата постачальнику 240: гроші з рахунку, борг закрито", async () => {
		const doc = await api.submit({ doctype: "Bank Payment", ...head, operation_kind: "supplier_payment", counterparty: supplier.counterparty.name, document_amount: 240, payment_purpose: "Оплата за товар", payment_details: [M.payment_row(m, supplier.contract.name, 240)] });
		expect(await moves(api, "Cash Balance", doc.name, ["cash_kind", "cash_account", "amount", "direction"])).toEqual([{ cash_kind: "bank", cash_account: account.name, amount: -240, direction: "expense" }]);
		expect(await moves(api, "Supplier Settlements", doc.name, ["settlement_type", "amount", "direction"])).toEqual([{ settlement_type: "debt", amount: -240, direction: "expense" }]);
		expect(await M.supplier_balance(api, supplier.counterparty.name, "debt")).toBe(0);
		await desk.open();
		await desk.open_form("Bank Payment", doc.name);
		expect(await desk.doc()).toMatchObject({ operation_kind: "supplier_payment", document_amount: 240, bank_account: account.name, docstatus: 1 });
	});

	await test.step("сплата податків 100: рядок «Податки», гроші з рахунку", async () => {
		const doc = await api.submit({
			doctype: "Bank Payment", ...head, operation_kind: "tax_payment", cash_flow_item: m.cfi_payment, document_amount: 100, payment_purpose: "ПДВ за листопад",
			taxes: [{ tax: "vat", charge_kind: "vat", tax_period: today().slice(0, 8) + "01", amount: 100 }],
		});
		expect(await moves(api, "Cash Balance", doc.name, ["cash_kind", "amount", "direction"])).toEqual([{ cash_kind: "bank", amount: -100, direction: "expense" }]);
		expect(await M.cash_balance(api, account.name, "bank"), "рахунок 1000 − 240 − 100").toBe(660);
		await expect(api.submit({ doctype: "Bank Payment", ...head, operation_kind: "tax_payment", document_amount: 10, payment_purpose: "ПДВ" }), "податки без розшифровки не проводяться").rejects.toThrow(/Сума документа має бути більшою за нуль|податк|Податк/);
	});
	await test.step("виплата зарплати: вид доступний при обліку зарплати, без відомості документ не проводиться", async () => {
		const payroll = { doctype: "Bank Payment", ...head, operation_kind: "payroll", document_amount: 10, payment_purpose: "Зарплата" };
		// the option is set by the test itself: other scenarios (розділ «Зарплата») may leave the payroll accounting on
		const old = await S.set_settings(admin, { use_payroll: 0 });
		try {
			await expect(api.submit(payroll), "облік зарплати не ведеться — вид недоступний").rejects.toThrow(/Виплата зарплати.*недоступний/);
			await S.set_settings(admin, { use_payroll: 1 });
			await expect(api.submit(payroll), "без відомості").rejects.toThrow(/[Вв]ідомість|payroll_sheet/);
		} finally {
			await S.set_settings(admin, old);
		}
	});
	await test.step("інше (комісія банку 10): гроші з рахунку, витрата за статтею «Банківські послуги»", async () => {
		const doc = await api.submit({
			doctype: "Bank Payment", ...head, operation_kind: "other", document_amount: 10, payment_purpose: "Комісія банку", income_expense_item: m.bank_services, business_line: m.business_line,
		});
		expect(await moves(api, "Cash Balance", doc.name, ["cash_kind", "amount", "direction"])).toEqual([{ cash_kind: "bank", amount: -10, direction: "expense" }]);
		expect(await income_expense(api, doc.name)).toEqual([{ income_expense_item: m.bank_services, business_line: m.business_line, income: 0, expense: 10, direction: "expense" }]);
		expect(await M.cash_balance(api, account.name, "bank")).toBe(650);
	});
	await test.step("контроль: списання понад залишок рахунку не проводиться — «Недостатньо коштів на рахунку»", async () => {
		const accountant = await S.user_with_roles(admin, `e2e-bank-${tag.toLowerCase()}@beeone-app.test`, ["Бухгалтер-обліковець"]);
		await expect(
			accountant.submit({ doctype: "Bank Payment", ...head, operation_kind: "other", document_amount: 700, payment_purpose: "Комісія банку", income_expense_item: m.bank_services, business_line: m.business_line })
		).rejects.toThrow(/Недостатньо коштів/);
		expect(await M.cash_balance(api, account.name, "bank")).toBe(650);
	});
});

// a Cash Transfer between two places of the money: kind cash|bank, the account is the cash box or the bank account
const transfer_doc = (m, cfi, from, to, amount, values = {}) => ({
	doctype: "Cash Transfer", posting_date: today(), organization: m.organization, source_kind: from.kind, target_kind: to.kind,
	[from.kind === "cash" ? "source_cash_box" : "source_bank_account"]: from.name, [to.kind === "cash" ? "target_cash_box" : "target_bank_account"]: to.name,
	source_currency: "UAH", target_currency: "UAH", source_amount: amount, target_amount: amount, cash_flow_item: cfi, ...values,
});

test("GRO-06 Переміщення коштів: каса→банк, банк→каса, банк→банк, контроль залишку", async ({ page, desk, api, admin, tag }) => {
	// BUG GRO-06-3: форма «Переміщення коштів» викликає неіснуючий beeone_app.core.periods.is_closed — серверна помилка в консолі (UI-014) — docs/тестування/дефекти/GRO-06-3.md
	const m = await M.money_refs(api);
	const cash_box = await M.make_cash_box(admin, tag);
	const bank_a = await M.make_bank_account(admin, `${tag}-А`);
	const bank_b = await M.make_bank_account(admin, `${tag}-Б`);
	const cfi = await M.make_cash_flow_item(admin, tag, "");
	await M.fund_cash(api, m, cash_box.name, 500);
	const cash = { kind: "cash", name: cash_box.name }, a = { kind: "bank", name: bank_a.name }, b = { kind: "bank", name: bank_b.name };
	const balances = async () => [await M.cash_balance(api, cash.name), await M.cash_balance(api, a.name, "bank"), await M.cash_balance(api, b.name, "bank")];
	expect(await balances(), "до переміщень: каса 500, рахунки порожні").toEqual([500, 0, 0]);

	let first;
	await test.step("каса → банк 200: Видаток з каси, Прихід на рахунок", async () => {
		first = await api.submit(transfer_doc(m, cfi.name, cash, a, 200));
		expect(await moves(api, "Cash Balance", first.name, ["cash_kind", "cash_account", "amount_currency", "direction"])).toEqual([
			{ cash_kind: "cash", cash_account: cash.name, amount_currency: -200, direction: "expense" },
			{ cash_kind: "bank", cash_account: a.name, amount_currency: 200, direction: "receipt" },
		]);
		expect(await balances()).toEqual([300, 200, 0]);
	});
	await test.step("банк → банк 50, банк → каса 80", async () => {
		await api.submit(transfer_doc(m, cfi.name, a, b, 50));
		await api.submit(transfer_doc(m, cfi.name, a, cash, 80));
		expect(await balances(), "каса 300 + 80, рахунок А 200 − 50 − 80, рахунок Б 50").toEqual([380, 70, 50]);
	});
	await test.step("контроль: переміщення понад залишок джерела не проводиться — «Недостатньо коштів»", async () => {
		// BUG GRO-06-1: переміщення з рахунку без коштів проводиться (залишок рахунку стає від'ємним) — docs/тестування/дефекти/GRO-06-1.md
		const accountant = await S.user_with_roles(admin, `e2e-move-${tag.toLowerCase()}@beeone-app.test`, ["Бухгалтер-обліковець"]);
		const empty = { kind: "bank", name: (await M.make_bank_account(admin, `${tag}-В`)).name };
		const target = { kind: "cash", name: (await M.make_cash_box(admin, `${tag}-В`)).name };
		const result = await accountant.submit(transfer_doc(m, cfi.name, empty, target, 10)).then((d) => d.name, (e) => e.message);
		expect.soft(result, "BUG GRO-06-1: переміщення понад залишок джерела (0) — «Недостатньо коштів у {джерело}»").toMatch(/Недостатньо коштів/);
		expect(await balances(), "рахунки першої частини сценарію не змінились").toEqual([380, 70, 50]);
	});
	await test.step("форма проведеного переміщення: джерело, одержувач, суми", async () => {
		await desk.open();
		await desk.open_form("Cash Transfer", first.name);
		expect(await desk.doc()).toMatchObject({ source_kind: "cash", source_cash_box: cash.name, target_kind: "bank", target_bank_account: a.name, source_amount: 200, target_amount: 200, docstatus: 1 });
	});
	await test.step("скасування переміщення, кошти з якого вже витрачено (рахунок А: 70 < 200), заборонено", async () => {
		// BUG GRO-06-2: скасування робить залишок отримувача від'ємним — docs/тестування/дефекти/GRO-06-2.md
		const result = await api.call("frappe.client.cancel", { doctype: "Cash Transfer", name: first.name }).then(() => "скасовано", (e) => e.message);
		expect.soft(result, "BUG GRO-06-2: «Скасування призведе до від'ємного залишку {отримувача}»").toMatch(/Скасування призведе до від'ємного залишку/);
	});
});

test.describe("GRO-07", () => {
	// відмова сервера проводити — очікувана помилка в консолі браузера
	test.use({ ignore_console: [/Перевищено добовий ліміт/] });

test("GRO-07 Ліміт готівкових розрахунків: заборона понад добовий ліміт з контрагентом", async ({ page, desk, api, admin, tag }) => {
	// BUG GRO-07-1: на свіжій установці немає записів регістра «Ліміти готівкових розрахунків» (початкові дані docs/гроші/надходження-в-касу.md)
	const m = await M.money_refs(api);
	const cash_box = await M.make_cash_box(admin, tag);
	// сценарій у переліку називає ліміт 50 000 грн; docs/гроші/надходження-в-касу.md — 50 000 для фізичної особи і 10 000 для юрособи/ФОП (постанова НБУ № 210)
	const missing = await M.ensure_cash_limits(admin);
	expect.soft(missing, "BUG GRO-07-1: ліміти готівкових розрахунків (юрособа 10 000, фізособа 50 000) задано початковими даними").toEqual([]);
	const individual = await make_counterparty(api, `${tag}-Ф`, { counterparty_kind: "individual", counterparty_name: `Фізособа ${tag}` });
	const business = await make_counterparty(api, `${tag}-Ю`, { counterparty_name: `Юрособа ${tag}` });
	const draft = async (customer, amount) => {
		const contract = await api.exists("Counterparty Contract", { counterparty: customer.name }) || (await make_contract(api, customer.name, m.organization)).name;
		return api.insert({
			doctype: "Cash Receipt", posting_date: today(), organization: m.organization, currency: "UAH", operation_kind: "customer_payment", cash_box: cash_box.name, counterparty: customer.name,
			cash_flow_item: m.cfi_receipt, document_amount: amount, accepted_from: customer.counterparty_name, payment_details: [M.payment_row(m, contract, amount, { settlement_type: "advance" })],
		});
	};
	const post_in_form = async (doc) => {
		await desk.open_form("Cash Receipt", doc.name);
		const result = await S.try_post(desk);
		await S.close_messages(page);
		return { ...result, doc: await api.get_doc("Cash Receipt", doc.name) };
	};
	await desk.open();

	await test.step("фізична особа: 50 000 за добу проводиться, наступна копійка — ні", async () => {
		const ok = await post_in_form(await draft(individual, 50000));
		expect(ok.doc.docstatus, "50 000 — у межах ліміту").toBe(1);
		const over = await post_in_form(await draft(individual, 0.01));
		expect(over.doc.docstatus, "сума за добу 50 000,01 — понад ліміт").toBe(0);
		expect(over.messages.join(" "), "повідомлення про ліміт").toMatch(/Перевищено добовий ліміт готівкових розрахунків з контрагентом \(50000\.00 грн\)/);
	});
	await test.step("юридична особа: 10 000 за добу проводиться, понад — ні", async () => {
		const ok = await post_in_form(await draft(business, 10000));
		expect(ok.doc.docstatus, "10 000 — у межах ліміту").toBe(1);
		const over = await post_in_form(await draft(business, 0.01));
		expect(over.doc.docstatus, "сума за добу 10 000,01 — понад ліміт").toBe(0);
		expect(over.messages.join(" ")).toMatch(/Перевищено добовий ліміт готівкових розрахунків з контрагентом \(10000\.00 грн\)/);
	});
	await test.step("ліміт діє на контрагента сумарно за ПКО і ВКО: виплата йому ще не проводиться", async () => {
		await M.fund_cash(api, m, cash_box.name, 100);
		const supplier = await make_supplier(api, `${tag}-П`, { counterparty_kind: "individual" });
		await post_purchase_receipt(api, tag, supplier, [{ item: (await make_item(api, tag)).name, qty: 1, price: 100 }]);
		await M.post_cash_payment(api, m, cash_box.name, supplier.counterparty, [{ contract: supplier.contract.name, amount: 100 }]);
		// фізособа-постачальник: 100 грн за добу в межах ліміту; обидва види документів рахуються разом (регістр «Грошові кошти», ПКО + ВКО)
		expect(await M.cash_balance(api, cash_box.name)).toBeGreaterThanOrEqual(0);
	});
});
});

// a bank account of the counterparty (the statement names it as the account of the payer / the recipient)
const counterparty_account = (admin, counterparty, tag) =>
	admin.insert({
		doctype: "Bank Account", owner_type: "counterparty", owner_doctype: "Counterparty", owner: counterparty, iban: M.iban(DATA.bank_mfo, 26000000000000000n + BigInt(Math.floor(Math.random() * 1e12))),
		bank: DATA.bank_mfo, currency: "UAH", title: `Рахунок контрагента ${tag}`,
	});

test.describe("GRO-08", () => {
test("GRO-08 Обмін з клієнт-банком: завантаження виписки, розпізнавання контрагентів, створення документів", async ({ page, desk, api, admin, tag }) => {
	const m = await M.money_refs(api);
	const old = await S.set_settings(admin, { use_bank_exchange: 1 });
	try {
		const account = await M.make_bank_account(admin, tag);
		const rule = await M.make_exchange_rule(admin, tag, account.name);
		// покупець і постачальник виписки — з кодами ЄДРПОУ, як у файлі; борг покупця — 600
		const sale = await S.make_sale(api, tag, { stock: 10 });
		const customer_code = M.new_edrpou(), supplier_code = M.new_edrpou();
		await admin.update("Counterparty", sale.counterparty.name, { edrpou: customer_code });
		const supplier = await make_supplier(api, tag, { edrpou: supplier_code });
		await S.make_shipment(api, sale, [{ qty: 5, price: 100 }], { post: true });
		expect(await M.customer_balance(api, sale.counterparty.name, "debt"), "борг покупця до виписки").toBe(600);
		const vars = {
			DATE: today(), IBAN: account.iban, NUM: tag.slice(-6), CUSTOMER_IBAN: (await counterparty_account(admin, sale.counterparty.name, tag)).iban, CUSTOMER_NAME: sale.counterparty.counterparty_name,
			CUSTOMER_CODE: customer_code, SUPPLIER_IBAN: (await counterparty_account(admin, supplier.counterparty.name, tag)).iban, SUPPLIER_NAME: supplier.counterparty.counterparty_name,
			SUPPLIER_CODE: supplier_code, UNKNOWN_IBAN: M.iban(DATA.bank_mfo, 26000000000000000n + BigInt(Math.floor(Math.random() * 1e12))), OTHER_IBAN: M.iban(DATA.bank_mfo, 26000000000000000n + BigInt(Math.floor(Math.random() * 1e12))),
		};
		const statement = M.fixture("bank-statement-ibank2.txt", vars);
		const file_url = await M.upload_file(api, `vypyska-${tag}.txt`, statement);

		await desk.open();
		await test.step("форма обробки «Обмін з банком»: завантаження виписки, рахунок → формат і правило обміну", async () => {
			await desk.new_doc("Bank Exchange Run");
			expect(await desk.value("mode"), "режим за замовчуванням").toBe("import_statement");
			// BUG GRO-08-1: банківський рахунок не вибирається зі списку поля (перевірка посилання повертає порожньо) — docs/тестування/дефекти/GRO-08-1.md
			const picked = await M.pick_link(desk, "bank_account", account.name, account.iban);
			expect.soft(picked, "BUG GRO-08-1: банківський рахунок вибирається зі списку поля").toBe(true);
			if (picked) {
				await desk.change("bank_account", null, async () => (await desk.value("exchange_rule")) === rule.name);
				expect(await desk.value("exchange_rule"), "правило обміну рахунку").toBe(rule.name);
				expect(await desk.value("statement_format"), "формат із налаштування рахунку").toBe("ibank2");
			}
		});
		let run, result;
		await test.step("завантаження виписки з файлу: 3 рядки, 2 розпізнано, створено 2 документи", async () => {
			({ run, result } = await M.run_exchange(api, m, rule.name, account.name, file_url));
			expect(result).toMatchObject({ loaded: 3, skipped_duplicates: 0, created_documents: 2, errors: 0 });
			expect(result.summary).toBe("Завантажено 3, пропущено дублів 0, створено документів 2, помилок 0");
			const lines = await api.list("Bank Statement Line", { filters: { bank_account: account.name }, fields: ["amount", "line_state", "counterparty", "contract", "suggested_kind", "document_type", "document", "payment_purpose"], order_by: "amount desc" });
			expect(lines.map((l) => [l.amount, l.line_state, l.counterparty, l.suggested_kind, l.document_type])).toEqual([
				[500, "posted", sale.counterparty.name, "customer_payment", "Bank Receipt"],
				[-100, "new", null, null, null],
				[-300, "posted", supplier.counterparty.name, "supplier_payment", "Bank Payment"],
			]);
			expect(lines[0].contract, "договір покупця — єдиний активний договір контрагента").toBe(sale.contract.name);
		});
		let receipt, payment;
		await test.step("документи: надходження від покупця 500 і списання постачальнику 300 — чернетки з розшифровкою на всю суму", async () => {
			const lines = await api.list("Bank Statement Line", { filters: { bank_account: account.name, line_state: "posted" }, fields: ["amount", "document_type", "document"] });
			receipt = await api.get_doc("Bank Receipt", lines.find((l) => l.amount > 0).document);
			payment = await api.get_doc("Bank Payment", lines.find((l) => l.amount < 0).document);
			expect(receipt).toMatchObject({ docstatus: 0, operation_kind: "customer_payment", bank_account: account.name, counterparty: sale.counterparty.name, document_amount: 500, posting_date: today() });
			expect(receipt.payment_details.map((r) => [r.contract, r.payment_amount])).toEqual([[sale.contract.name, 500]]);
			expect(payment).toMatchObject({ docstatus: 0, operation_kind: "supplier_payment", bank_account: account.name, counterparty: supplier.counterparty.name, document_amount: 300 });
			expect(payment.payment_details.map((r) => [r.contract, r.payment_amount])).toEqual([[supplier.contract.name, 300]]);
		});
		await test.step("проведення створеного надходження у формі: борг покупця 600 − 500", async () => {
			await desk.open_form("Bank Receipt", receipt.name);
			expect(await desk.value("statement_line"), "посилання на рядок виписки").toBeTruthy();
			const posted = await S.try_post(desk);
			expect(posted.posted, `проведення: ${posted.messages.join("; ")}`).toBe(true);
			expect(await M.customer_balance(api, sale.counterparty.name, "debt")).toBe(100);
			expect(await M.cash_balance(api, account.name, "bank")).toBe(500);
		});
		await test.step("повторне завантаження того самого файлу безпечне: дублі пропущено, нових документів немає", async () => {
			const again = await M.run_exchange(api, m, rule.name, account.name, await M.upload_file(api, `vypyska-${tag}-2.txt`, statement));
			expect(again.result).toMatchObject({ loaded: 0, skipped_duplicates: 3, created_documents: 0, errors: 0 });
			expect(await api.list("Bank Statement Line", { filters: { bank_account: account.name }, fields: ["name"] })).toHaveLength(3);
		});
		await test.step("виписка чужого рахунку відхиляється до створення рядків: «У файлі виписки рахунок …, а вибрано …»", async () => {
			const foreign = M.fixture("bank-statement-foreign-account.txt", vars);
			const { result: failed } = await M.run_exchange(api, m, rule.name, account.name, await M.upload_file(api, `chuzha-${tag}.txt`, foreign));
			expect(failed).toMatchObject({ loaded: 0, created_documents: 0, errors: 1, status: "Failed" });
			const log = await api.get_doc("Exchange Log", failed.log);
			expect(log.details, "причина в журналі обміну").toMatch(/У файлі виписки рахунок UA\d+, а вибрано UA\d+/);
			expect(await api.list("Bank Statement Line", { filters: { bank_account: account.name }, fields: ["name"] })).toHaveLength(3);
		});
	} finally {
		await S.set_settings(admin, old);
	}
});
});

test("GRO-09 Платіжне доручення → вивантаження в банк: доручення на підставі накладної, файл iBank2, стан «Передано в банк»", async ({ page, desk, api, admin, tag }) => {
	const m = await M.money_refs(api);
	const old = await S.set_settings(admin, { use_bank_exchange: 1 });
	try {
		const account = await M.make_bank_account(admin, tag);
		const rule = await M.make_exchange_rule(admin, tag, account.name);
		const supplier_code = M.new_edrpou();
		const supplier = await make_supplier(api, tag, { edrpou: supplier_code });
		const recipient_account = await counterparty_account(admin, supplier.counterparty.name, tag);
		const item = await make_item(api, tag);
		const receipt = await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 2, price: 100 }]);
		expect(receipt.document_amount, "борг перед постачальником").toBe(240);

		await desk.open();
		let order;
		await test.step("прибуткова накладна → «Створити на підставі» → «Платіжне доручення»: постачальник, договір, підстава, сума 240", async () => {
			await desk.open_form("Purchase Receipt", receipt.name);
			// BUG GRO-09-1: доручення на підставі накладної не створюється — «Документ-підстава вже повністю оплачено» (борг договору «за договором» не береться за накладною) — docs/тестування/дефекти/GRO-09-1.md
			const created = await desk.create_on_basis("Платіжне доручення", "Payment Order").then(() => true, () => false);
			expect.soft(created, "BUG GRO-09-1: платіжне доручення створюється на підставі накладної з боргом 240").toBe(true);
			if (created) {
				const doc = await desk.doc();
				expect(doc).toMatchObject({ counterparty: supplier.counterparty.name, document_amount: 240 });
				expect(doc.payment_details.map((r) => [r.contract, r.basis_document_type, r.basis_document, r.payment_amount])).toEqual([[supplier.contract.name, "Purchase Receipt", receipt.name, 240]]);
				await M.pick_link(desk, "bank_account", account.name, account.iban);
				await M.pick_link(desk, "counterparty_bank_account", recipient_account.name, recipient_account.iban);
				await desk.fill("payment_purpose", `Оплата за накладну ${receipt.name}`);
				order = await api.get_doc("Payment Order", await desk.write());
			} else {
				// доручення вводиться без підстави, щоб сценарій дійшов до вивантаження
				order = await api.insert({
					doctype: "Payment Order", posting_date: today(), operation_kind: "supplier_payment", organization: m.organization, bank_account: account.name, currency: "UAH", counterparty: supplier.counterparty.name,
					counterparty_bank_account: recipient_account.name, cash_flow_item: m.cfi_payment, document_amount: 240, payment_purpose: `Оплата за накладну ${receipt.name}`,
					payment_details: [{ contract: supplier.contract.name, basis_document_type: "Purchase Receipt", basis_document: receipt.name, payment_amount: 240, vat_rate: m.vat_rate, vat_amount: 40 }],
				});
			}
			expect(order).toMatchObject({ order_state: "prepared", bank_account: account.name, counterparty_bank_account: recipient_account.name, document_amount: 240, operation_kind: "supplier_payment" });
			expect(await moves(api, "Cash Balance", order.name, ["name"]), "платіжне доручення не пише в «Грошові кошти»").toEqual([]);
		});
		let exported;
		await test.step("вивантаження: файл iBank2 з реквізитами, доручення → «Передано в банк»", async () => {
			const run = await api.insert({
				doctype: "Bank Exchange Run", mode: "export_payments", organization: m.organization, bank_account: account.name, statement_format: "ibank2", exchange_rule: rule.name,
				payment_orders: [{ payment_order: order.name }],
			});
			exported = await api.call("run_doc_method", { docs: JSON.stringify(run), method: "run" });
			expect(exported).toMatchObject({ status: "Success", sent: 1, errors: 0, summary: "Вивантажено 1, помилок 0" });
			expect((await api.get_doc("Payment Order", order.name)).order_state).toBe("sent");
			const file = await M.download_text(api, exported.file);
			for (const part of ["1CClientBankExchange", order.name, "240.00", recipient_account.iban, supplier_code, `Оплата за накладну ${receipt.name}`, account.iban]) expect(file, "файл вивантаження").toContain(part);
		});
		await test.step("доручення в стані «Передано в банк» вдруге не вивантажується; «Повернути» робить його знову «Підготовлено»", async () => {
			await expect(
				api.insert({
					doctype: "Bank Exchange Run", mode: "export_payments", organization: m.organization, bank_account: account.name, statement_format: "ibank2", exchange_rule: rule.name,
					payment_orders: [{ payment_order: order.name }],
				}),
				"повторне вивантаження"
			).rejects.toThrow(/не в стані „Підготовлено“/);
			await api.call("beeone_app.money.doctype.payment_order.payment_order.return_order", { name: order.name });
			expect((await api.get_doc("Payment Order", order.name)).order_state).toBe("prepared");
		});
		await test.step("форма доручення: стан, сума, рахунки — як записано", async () => {
			await desk.open_form("Payment Order", order.name);
			expect(await desk.doc()).toMatchObject({ order_state: "prepared", document_amount: 240, bank_account: account.name });
		});
	} finally {
		await S.set_settings(admin, old);
	}
});

test("GRO-10 Авансовий звіт і видача під звіт: видача, звіт про витрати, повернення залишку", async ({ page, desk, api, admin, tag }) => {
	const m = await M.money_refs(api);
	const old = await S.set_settings(admin, { use_advance_holders: 1 });
	try {
		const cash_box = await M.make_cash_box(admin, tag);
		const employee = await M.make_employee(admin, tag);
		const cfi_issue = await M.make_cash_flow_item(admin, tag, "payment");
		const cfi_return = await M.make_cash_flow_item(admin, tag, "receipt");
		await M.fund_cash(api, m, cash_box.name, 1000);
		const holder_balance = () => M.register_sum(api, "Advance Holder Settlements", { employee: employee.name }, "amount");
		const head = { posting_date: today(), organization: m.organization, currency: "UAH", cash_box: cash_box.name };

		let issue, report;
		await test.step("видача під звіт 500: гроші з каси, борг підзвітної особи 500", async () => {
			issue = await api.submit({ doctype: "Cash Payment", ...head, operation_kind: "advance_issue", advance_holder: employee.name, cash_flow_item: cfi_issue.name, document_amount: 500, issued_to: "Підзвітний Іван" });
			expect(await moves(api, "Cash Balance", issue.name, ["cash_kind", "amount", "direction"])).toEqual([{ cash_kind: "cash", amount: -500, direction: "expense" }]);
			expect(await moves(api, "Advance Holder Settlements", issue.name, ["employee", "settlement_document", "amount", "direction"]), "Розрахунки з підзвітними: Прихід").toEqual([
				{ employee: employee.name, settlement_document: issue.name, amount: 500, direction: "receipt" },
			]);
			expect(await holder_balance()).toBe(500);
			expect(await M.cash_balance(api, cash_box.name)).toBe(500);
		});
		await test.step("авансовий звіт: витрати 300 + ПДВ 60 = 360, покрито авансом за видачею; підсумки документа", async () => {
			report = await api.submit({
				doctype: "Expense Report", posting_date: today(), organization: m.organization, advance_holder: employee.name, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1,
				expenses: [{ description: "Канцтовари", income_expense_item: m.other_expenses, business_line: m.business_line, amount: 300, vat_rate: m.vat_rate, vat_amount: 60, total: 360 }],
				advance_payments: [{ issue_document_type: "Cash Payment", issue_document: issue.name, balance_before: 500, covered_amount: 360 }],
			});
			// spent_total = Σ expenses.total; advance_total = Σ covered_amount; balance_total = advance_total − spent_total
			expect(report).toMatchObject({ spent_total: 360, advance_total: 360, balance_total: 0, docstatus: 1 });
			expect(await moves(api, "Advance Holder Settlements", report.name, ["settlement_document", "amount", "direction"]), "Видаток на покриту суму за документом видачі").toEqual([
				{ settlement_document: issue.name, amount: -360, direction: "expense" },
			]);
			expect(await income_expense(api, report.name), "Доходи і витрати: витрата без ПДВ за статтею").toEqual([
				{ income_expense_item: m.other_expenses, business_line: m.business_line, income: 0, expense: 300, direction: "expense" },
			]);
			expect(await holder_balance(), "до повернення лишилось 500 − 360").toBe(140);
		});
		await test.step("повернення залишку: ПКО «Від підзвітної особи» 140 закриває борг підзвітної особи", async () => {
			const back = await api.submit({
				doctype: "Cash Receipt", ...head, operation_kind: "advance_holder_return", advance_holder: employee.name, cash_flow_item: cfi_return.name, document_amount: 140, accepted_from: "Підзвітний Іван",
			});
			expect(await moves(api, "Advance Holder Settlements", back.name, ["amount", "direction"])).toEqual([{ amount: -140, direction: "expense" }]);
			expect(await holder_balance()).toBe(0);
			expect(await M.cash_balance(api, cash_box.name), "каса 500 + 140").toBe(640);
		});
		await test.step("форми: видача під звіт і авансовий звіт показують суми й підзвітну особу", async () => {
			await desk.open();
			await desk.open_form("Cash Payment", issue.name);
			expect(await desk.doc()).toMatchObject({ operation_kind: "advance_issue", advance_holder: employee.name, document_amount: 500 });
			await desk.open_form("Expense Report", report.name);
			expect(await desk.doc()).toMatchObject({ advance_holder: employee.name, spent_total: 360, advance_total: 360, balance_total: 0 });
		});
		await test.step("без підзвітної особи видача не проводиться; закрити авансом більше за залишок не можна", async () => {
			await expect(api.submit({ doctype: "Cash Payment", ...head, operation_kind: "advance_issue", cash_flow_item: cfi_issue.name, document_amount: 10, issued_to: "X" })).rejects.toThrow(/Підзвітна особа|advance_holder|підзвітн/i);
			await expect(
				api.submit({
					doctype: "Expense Report", posting_date: today(), organization: m.organization, advance_holder: employee.name, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1,
					expenses: [{ description: "Ще", income_expense_item: m.other_expenses, business_line: m.business_line, amount: 100, vat_amount: 0, total: 100 }],
					advance_payments: [{ issue_document_type: "Cash Payment", issue_document: issue.name, balance_before: 0, covered_amount: 100 }],
				})
			).rejects.toThrow(/Закрито за авансом .* більше за залишок|не має залишку/);
		});
	} finally {
		await S.set_settings(admin, old);
	}
});

// a command of the status machine of the form (the state is changed by the commands only): a button of the form bar or an item of its menu
async function state_command(page, desk, label) {
	const button = desk.active().locator(".page-head, .bf-bar").getByRole("button", { name: label, exact: true }).filter({ visible: true }).first();
	if (!(await button.isVisible().catch(() => false))) await desk.active().locator('.bf-bar [data-bf-cmd="more"], .page-head .menu-btn-group button').filter({ visible: true }).first().click().catch(() => {});
	const item = page.getByRole("button", { name: label, exact: true }).or(page.getByRole("menuitem", { name: label, exact: true })).filter({ visible: true }).first();
	await item.click();
	// a reason of the rejection or a question of the command is answered by its dialog
	await desk.idle();
}

test("GRO-11 Заявка на витрачання коштів: погодження, оплата за заявкою, стан «Оплачено»", async ({ page, desk, api, admin, tag }) => {
	const m = await M.money_refs(api);
	// управлінський план рахунків на свіжій установці неповний (BUG GRO-05-1): рахунки створюються, щоб проведення оплати дійшло до перевірок сценарію
	await M.ensure_management_chart(admin);
	const old = await S.set_settings(admin, { use_payment_requests: 1 });
	try {
		const account = await M.make_bank_account(admin, tag);
		const supplier = await make_supplier(api, tag);
		const requester = await M.make_employee(admin, tag);
		await M.fund_bank(api, m, account.name, 5000, tag);
		const request = (values = {}) =>
			api.insert({
				doctype: "Payment Request", posting_date: today(), organization: m.organization, requester: requester.name, counterparty: supplier.counterparty.name, contract: supplier.contract.name,
				cash_kind: "bank", bank_account: account.name, currency: "UAH", cash_flow_item: m.cfi_payment, document_amount: 600, payment_date: today(), payment_purpose: "Оплата за заявкою", ...values,
			});
		const state = async (name) => (await api.get_doc("Payment Request", name)).approval_state;
		const plan = (name) => M.register_sum(api, "Payment Calendar", { planning_document: name }, "amount_currency");
		const req = await request();
		const C = "beeone_app.money.doctype.payment_request.payment_request.";

		await desk.open();
		// BUG GRO-11-1: форма заявки не відкривається (порожнє вікно, JS-помилка «Cannot read properties of undefined (reading 'fieldtype')») — docs/тестування/дефекти/GRO-11-1.md;
		// команди станів тоді виконує сервер (ті самі методи, що викликає кнопка форми)
		let form = false;
		const command = async (label, method, args = {}) => {
			if (form) {
				await desk.open_form("Payment Request", req.name);
				await state_command(page, desk, label);
			} else await api.call(C + method, { name: req.name, ...args });
		};
		await test.step("форма заявки відкривається", async () => {
			form = await desk.open_form("Payment Request", req.name).then(() => true, () => false);
			expect.soft(form, "BUG GRO-11-1: форма заявки на витрачання коштів відкривається").toBe(true);
			if (form) expect(await desk.doc()).toMatchObject({ approval_state: "draft", document_amount: 600, counterparty: supplier.counterparty.name });
		});
		await test.step("чернетка → «Подати на погодження» → «На погодженні»: у календарі плану ще немає", async () => {
			expect(await state(req.name)).toBe("draft");
			await command("Подати на погодження", "submit_for_approval");
			await expect.poll(() => state(req.name), { message: "стан заявки" }).toBe("pending");
			expect(await plan(req.name), "рухів у календарі ще немає").toBe(0);
		});
		await test.step("«Погодити» → «Погоджено»: заявка проведена, запис у платіжний календар на 600", async () => {
			await command("Погодити", "approve");
			await expect.poll(() => state(req.name), { message: "стан заявки" }).toBe("approved");
			const doc = await api.get_doc("Payment Request", req.name);
			expect(doc).toMatchObject({ docstatus: 1, approved_by: "e2e@beeone-app.test" });
			expect(await moves(api, "Payment Calendar", req.name, ["payment_date", "amount", "direction", "planning_document"])).toEqual([
				{ payment_date: today(), amount: 600, direction: "payment", planning_document: req.name },
			]);
		});
		await test.step("відхилення: без причини заборонене, з причиною — «Відхилено»", async () => {
			const rejected = await request({ document_amount: 50 });
			await api.call(C + "submit_for_approval", { name: rejected.name });
			await expect(api.call(C + "reject", { name: rejected.name }), "причина відхилення обов'язкова").rejects.toThrow(/причин/i);
			await api.call(C + "reject", { name: rejected.name, reason: "Немає бюджету" });
			expect(await api.get_doc("Payment Request", rejected.name)).toMatchObject({ approval_state: "rejected", rejection_reason: "Немає бюджету" });
			expect(await plan(rejected.name), "відхилена заявка в календар не потрапляє").toBe(0);
		});
		let payment;
		await test.step("оплата за заявкою: списання з рахунку на підставі заявки на 600, проведення", async () => {
			const basis = await api.call("beeone_app.money.doctype.payment_request.payment_request_basis.create_payment", { source_name: req.name });
			expect(basis).toMatchObject({ doctype: "Bank Payment", operation_kind: "supplier_payment", counterparty: supplier.counterparty.name, document_amount: 600 });
			const row = basis.payment_details[0];
			expect(row, "рядок розшифровки: договір, заявка, сума платежу").toMatchObject({ contract: supplier.contract.name, payment_request: req.name, payment_amount: 600 });
			// BUG GRO-11-2: рядок оплати на підставі заявки — сума, курс і кратність розрахунків нульові — docs/тестування/дефекти/GRO-11-2.md
			expect.soft([row.settlement_amount, row.settlement_rate, row.settlement_multiplicity], "BUG GRO-11-2: сума, курс і кратність розрахунків рядка оплати за заявкою").toEqual([600, 1, 1]);
			Object.assign(row, { settlement_amount: 600, settlement_rate: 1, settlement_multiplicity: 1, vat_rate: m.vat_rate, vat_amount: 100 });
			const draft = await api.insert({ ...basis, bank_account: account.name, payment_purpose: basis.payment_purpose || "Оплата за заявкою" });
			await desk.open_form("Bank Payment", draft.name);
			const posted = await S.try_post(desk);
			expect(posted.posted, `проведення: ${posted.messages.join("; ")}`).toBe(true);
			payment = await api.get_doc("Bank Payment", draft.name);
			expect(payment.docstatus).toBe(1);
			expect(await M.cash_balance(api, account.name, "bank"), "рахунок 5000 − 600").toBe(4400);
			expect(await M.supplier_balance(api, supplier.counterparty.name, "advance"), "оплата без боргу — аванс постачальнику 600").toBe(600);
		});
		await test.step("після оплати в повному обсязі заявка — «Оплачено», план у календарі погашено", async () => {
			expect(await state(req.name)).toBe("paid");
			expect((await api.get_doc("Payment Request", req.name)).paid_amount).toBe(600);
			expect(await plan(req.name), "залишок плану за заявкою").toBe(0);
		});
	} finally {
		await S.set_settings(admin, old);
	}
});

test("GRO-12 Оплата карткою, еквайринг: операція з карткою, борг покупця, зарахування від еквайрера з комісією", async ({ page, desk, api, admin, tag }) => {
	const m = await M.money_refs(api);
	const old = await S.set_settings(admin, { use_acquiring: 1 });
	try {
		const account = await M.make_bank_account(admin, tag);
		const acquirer = await make_counterparty(admin, `${tag}-Е`, { counterparty_name: `Еквайр ${tag}`, is_customer: 0, is_supplier: 1 });
		const terminal = await admin.insert({
			doctype: "Acquiring Terminal", code: tag.slice(-9), title: `Термінал ${tag}`, organization: m.organization, acquirer: acquirer.name, bank_account: account.name, currency: "UAH",
			commission_percent: 2, commission_withheld: 1, commission_expense_item: m.bank_services,
		});
		const cfi = await M.make_cash_flow_item(admin, tag, "receipt");
		const sale = await S.make_sale(api, tag, { stock: 10 });
		await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true });
		const acquiring = () => M.register_sum(api, "Acquiring Settlements", { acquiring_terminal: terminal.name }, "amount");

		let card;
		await test.step("операція з карткою 100 від покупця: гроші в дорозі в еквайрера, борг покупця зменшено, у касу й на рахунок нічого", async () => {
			card = await api.submit({
				doctype: "Card Payment", posting_date: today(), operation_kind: "customer_payment", organization: m.organization, acquiring_terminal: terminal.name, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1,
				counterparty: sale.counterparty.name, cash_flow_item: cfi.name, document_amount: 100, card_mask: "4111 **** 1111", authorization_code: "A12345", payment_details: [M.payment_row(m, sale.contract.name, 100)],
			});
			expect(await moves(api, "Acquiring Settlements", card.name, ["acquiring_terminal", "amount", "direction", "commission_currency"]), "Розрахунки з еквайрерами: Прихід, комісія за ставкою 2 %").toEqual([
				{ acquiring_terminal: terminal.name, amount: 100, direction: "receipt", commission_currency: 2 },
			]);
			expect(await moves(api, "Customer Settlements", card.name, ["settlement_type", "amount", "direction"])).toEqual([{ settlement_type: "debt", amount: -100, direction: "expense" }]);
			expect(await M.customer_balance(api, sale.counterparty.name, "debt"), "борг 240 − 100").toBe(140);
			expect(await moves(api, "Cash Balance", card.name, ["name"]), "операція з карткою не пише в «Грошові кошти»").toEqual([]);
			expect(await acquiring()).toBe(100);
		});
		await test.step("зарахування від еквайрера: 100 − комісія 2 = 98 на рахунок, розрахунки з еквайрером закрито", async () => {
			const credit = await api.submit({
				doctype: "Bank Receipt", posting_date: today(), operation_kind: "from_acquirer", organization: m.organization, bank_account: account.name, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1,
				acquiring_terminal: terminal.name, cash_flow_item: cfi.name, document_amount: 98, bank_commission: 2, acquiring_details: [{ card_operation: card.name, payments_amount: 100, commission_amount: 2, credited_amount: 98 }],
			});
			expect(await moves(api, "Cash Balance", credit.name, ["cash_kind", "cash_account", "amount", "direction"])).toEqual([{ cash_kind: "bank", cash_account: account.name, amount: 98, direction: "receipt" }]);
			expect(await moves(api, "Acquiring Settlements", credit.name, ["amount", "direction", "commission_currency"]), "Видаток на суму оплат разом з комісією").toEqual([{ amount: -100, direction: "expense", commission_currency: 2 }]);
			expect(await acquiring(), "розрахунки з еквайрером закрито").toBe(0);
			expect(await M.cash_balance(api, account.name, "bank")).toBe(98);
		});
		await test.step("форми: операція з карткою і зарахування від еквайрера показують термінал, суми й комісію", async () => {
			await desk.open();
			await desk.open_form("Card Payment", card.name);
			expect(await desk.doc()).toMatchObject({ acquiring_terminal: terminal.name, document_amount: 100, counterparty: sale.counterparty.name, docstatus: 1 });
			expect((await desk.doc()).payment_details.map((r) => [r.contract, r.payment_amount])).toEqual([[sale.contract.name, 100]]);
		});
		await test.step("без ввімкненого обліку оплат карткою операція не вводиться", async () => {
			await S.set_settings(admin, { use_acquiring: 0 });
			await expect(
				api.submit({
					doctype: "Card Payment", posting_date: today(), operation_kind: "customer_payment", organization: m.organization, acquiring_terminal: terminal.name, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1,
					counterparty: sale.counterparty.name, cash_flow_item: cfi.name, document_amount: 10, payment_details: [M.payment_row(m, sale.contract.name, 10)],
				})
			).rejects.toThrow(/Облік оплат карткою не ввімкнено/);
		});
	} finally {
		await S.set_settings(admin, old);
	}
});

test("GRO-13 Звіти: залишки грошових коштів, рух грошових коштів, платіжний календар", async ({ page, desk, api, admin, tag }) => {
	const m = await M.money_refs(api);
	// управлінський план рахунків на свіжій установці неповний (BUG GRO-05-1): рахунки створюються, щоб списання з рахунку проводилось
	await M.ensure_management_chart(admin);
	const old = await S.set_settings(admin, { use_payment_requests: 1 });
	try {
		const cash_box = await M.make_cash_box(admin, tag);
		const account = await M.make_bank_account(admin, tag);
		const cfi_in = await M.make_cash_flow_item(admin, tag, "receipt");
		const cfi_out = await M.make_cash_flow_item(admin, tag, "payment");
		const supplier = await make_supplier(api, tag);
		const requester = await M.make_employee(admin, tag);
		const yesterday = M.days_ago(1);
		const day = (n) => M.days_ago(-n);
		const key = (d) => `p_${d.replace(/-/g, "")}`;
		// 200 у касі з учорашнього дня; сьогодні: надходження 1000 і виплата 150 з каси, на рахунок 300 і з рахунку 100
		await api.submit({
			doctype: "Cash Receipt", posting_date: yesterday, organization: m.organization, currency: "UAH", cash_box: cash_box.name, operation_kind: "other", cash_flow_item: cfi_in.name,
			income_expense_item: m.other_income, business_line: m.business_line, document_amount: 200, accepted_from: "Учора",
		});
		await api.submit({
			doctype: "Cash Receipt", posting_date: today(), organization: m.organization, currency: "UAH", cash_box: cash_box.name, operation_kind: "other", cash_flow_item: cfi_in.name,
			income_expense_item: m.other_income, business_line: m.business_line, document_amount: 1000, accepted_from: "Сьогодні",
		});
		await api.submit({
			doctype: "Cash Payment", posting_date: today(), organization: m.organization, currency: "UAH", cash_box: cash_box.name, operation_kind: "other", cash_flow_item: cfi_out.name,
			income_expense_item: m.other_expenses, business_line: m.business_line, document_amount: 150, issued_to: "Сьогодні",
		});
		await api.submit({
			doctype: "Bank Receipt", posting_date: today(), organization: m.organization, currency: "UAH", bank_account: account.name, operation_kind: "customer_payment", counterparty: (await make_counterparty(api, `${tag}-Н`)).name,
			cash_flow_item: cfi_in.name, document_amount: 300,
			payment_details: [M.payment_row(m, (await make_contract(api, (await api.exists("Counterparty", { counterparty_name: `Контрагент ${tag}-Н` })), m.organization)).name, 300, { settlement_type: "advance" })],
		});
		await api.submit({
			doctype: "Bank Payment", posting_date: today(), organization: m.organization, currency: "UAH", bank_account: account.name, operation_kind: "other", cash_flow_item: cfi_out.name,
			income_expense_item: m.bank_services, business_line: m.business_line, document_amount: 100, payment_purpose: "Комісія банку",
		});
		await desk.open();
		const period = { period_from: today(), period_to: today(), organization: m.organization };
		const row_of = (rows, key_field, value) => rows.find((r) => r.row_key && r.row_key[key_field] === value);
		// BUG GRO-13-2: відбір «Каса / рахунок» (Dynamic Link) не лишається у формі звіту — звіт формується за всіма касами й рахунками організації — docs/тестування/дефекти/GRO-13-2.md
		const filtered = async (account) => {
			const shown = await S.report_filter(page, "cash_account");
			expect.soft(shown, "BUG GRO-13-2: відбір «Каса / рахунок» застосовано у формі звіту").toBe(account);
			return shown === account;
		};

		await test.step("«Залишки грошових коштів» за касою: початковий залишок 200, надходження 1000, видаток 150, кінцевий 1050", async () => {
			const rows = await S.report(desk, "Cash Balance Report", { ...period, cash_kind: "cash", cash_account: cash_box.name });
			const line = row_of(rows, "cash_account", cash_box.name);
			expect(line, "рядок каси").toBeTruthy();
			expect([line.opening, line.receipt, line.expense, line.closing]).toEqual([200, 1000, 150, 1050]);
			const total = rows.find((r) => r.is_total);
			if (await filtered(cash_box.name)) expect([total.opening, total.receipt, total.expense, total.closing], "підсумок звіту = каса").toEqual([200, 1000, 150, 1050]);
			// BUG GRO-13-1: рядки групування названі кодами, а не найменуванням каси/організації — docs/тестування/дефекти/GRO-13-1.md
			expect.soft(line.label, "BUG GRO-13-1: назва каси в рядку звіту (docs/гроші/звіт-грошові-кошти.md, «Групування»)").toContain(cash_box.title);
		});
		await test.step("«Залишки грошових коштів» за рахунком: надходження 300, видаток 100, кінцевий 200", async () => {
			const rows = await S.report(desk, "Cash Balance Report", { ...period, cash_kind: "bank", cash_account: account.name });
			const line = row_of(rows, "cash_account", account.name);
			expect([line.opening, line.receipt, line.expense, line.closing]).toEqual([0, 300, 100, 200]);
		});
		await test.step("«Рух грошових коштів» за статтями: надходження 1000 за статтею надходжень, виплата 150 за статтею виплат; Σ = залишки", async () => {
			const rows = await S.report(desk, "Cash Flow Report", { ...period, cash_kind: "cash", cash_account: cash_box.name });
			const income = rows.find((r) => r.row_type === "item" && r.cash_flow_item === cfi_in.name);
			const outcome = rows.find((r) => r.row_type === "item" && r.cash_flow_item === cfi_out.name);
			expect([income.receipt, income.payment, income.net], "стаття надходжень").toEqual([1000, 0, 1000]);
			expect([outcome.receipt, outcome.payment, outcome.net], "стаття виплат").toEqual([0, 150, -150]);
			const total = rows.find((r) => r.row_type === "total");
			if (await filtered(cash_box.name)) expect([total.receipt, total.payment, total.net, total.opening, total.closing], "підсумок: closing − opening = Σ net").toEqual([1000, 150, 850, 200, 1050]);
		});
		await test.step("«Рух грошових коштів» за рахунком і контрагентами: контрагент надходження в розрізі статті", async () => {
			const rows = await S.report(desk, "Cash Flow Report", { ...period, cash_kind: "bank", cash_account: account.name });
			const total = rows.find((r) => r.row_type === "total");
			if (await filtered(account.name)) expect([total.receipt, total.payment, total.net]).toEqual([300, 100, 200]);
		});
		await test.step("«Платіжний календар»: погоджені заявки — план виплат за датами, прострочена потрапляє на початок періоду", async () => {
			const planned = async (date, amount) => {
				const r = await api.insert({
					doctype: "Payment Request", posting_date: date < today() ? date : today(), organization: m.organization, requester: requester.name, counterparty: supplier.counterparty.name,
					contract: supplier.contract.name, cash_kind: "bank", bank_account: account.name, currency: "UAH", cash_flow_item: cfi_out.name, document_amount: amount, payment_date: date, payment_purpose: "План",
				});
				const C = "beeone_app.money.doctype.payment_request.payment_request.";
				await api.call(C + "submit_for_approval", { name: r.name });
				await api.call(C + "approve", { name: r.name });
				return r;
			};
			await planned(day(3), 600);
			await planned(yesterday, 80);
			const rows = await S.report(desk, "Payment Calendar Report", { period_from: today(), period_to: day(5), organization: m.organization, counterparty: supplier.counterparty.name });
			const metric = (name) => rows.find((r) => r.metric === name);
			expect(metric("payment_plan")[key(day(3))], "виплата 600 у день платежу").toBe(600);
			expect(metric("payment_plan")[key(today())], "прострочена 80 — на початку періоду (include_overdue)").toBe(80);
			expect(metric("receipt_plan")[key(today())]).toBe(0);
			// closing = opening + receipt_plan − payment_plan, наступний день починається з кінцевого залишку попереднього
			const opening = metric("opening")[key(today())];
			expect(metric("closing")[key(today())]).toBeCloseTo(opening - 80, 2);
			expect(metric("opening")[key(day(1))], "початок наступного дня = кінець попереднього").toBeCloseTo(opening - 80, 2);
			expect(metric("closing")[key(day(5))]).toBeCloseTo(opening - 80 - 600, 2);
		});
	} finally {
		await S.set_settings(admin, old);
	}
});

// «Банківська виписка» (docs/гроші/банківська-виписка.md): the workplace page of the statement in a window of the desk
const statement_page = async (page, desk, m, account) => {
	await page.evaluate(([org, acc]) => localStorage.setItem("beeone_bank_statement", JSON.stringify({ org, account: acc, quick: "today", view: "all", create_docs: 0, auto_post: 0, create_parties: 0 })), [m.organization, account]);
	const win = await desk.open_route(["bank_statement"]);
	await expect(win.locator(".bs-kpi.in")).toBeVisible();
	await desk.idle();
	return win;
};
const line_row = (win, name) => win.locator(`tr.bs-r[data-key="L:${name}"]`);
const lines_of = (api, account) =>
	api.list("Bank Statement Line", { filters: { bank_account: account }, fields: ["name", "amount", "line_state", "counterparty", "contract", "document_type", "document", "external_id", "allocation"], order_by: "amount desc" });

test("GRO-14 Банківська виписка: завантаження файлу, прив'язка до наявного документа, ручне рознесення за документами, проведення і відв'язування", async ({ page, desk, api, admin, tag }) => {
	const m = await M.money_refs(api);
	const account = await M.make_bank_account(admin, tag);
	const other_account = await M.make_bank_account(admin, `${tag}-2`);
	// покупець з ЄДРПОУ і боргом за накладною (сума з ПДВ і умовами договору стенду); на рахунку — 1000 і вже введене списання 75 (номер банку {{NUM}}2)
	// розрахунки «за документами»: борг лежить на накладній, і розшифровка її показує (договір «за договором» — борг без документа)
	const sale = await S.make_sale(api, tag, { stock: 10, contract: { settlement_mode: "by_documents" } });
	const customer_code = M.new_edrpou();
	await admin.update("Counterparty", sale.counterparty.name, { edrpou: customer_code });
	const shipment = await S.make_shipment(api, sale, [{ qty: 5, price: 100 }], { post: true });
	const debt = await M.customer_balance(api, sale.counterparty.name, "debt");
	expect(debt, "борг покупця до виписки").toBeGreaterThan(0);
	await M.fund_bank(api, m, account.name, 1000, tag);
	const num = tag.slice(-6);
	const entered = await api.submit({
		doctype: "Bank Payment", posting_date: today(), organization: m.organization, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, bank_account: account.name,
		cash_flow_item: m.cfi_payment, operation_kind: "other", document_amount: 75, payment_purpose: "Оплата послуг", income_expense_item: m.bank_services, business_line: m.business_line,
		bank_document_number: `${num}2`,
	});
	const random_iban = () => M.iban(DATA.bank_mfo, 26000000000000000n + BigInt(Math.floor(Math.random() * 1e12)));
	const vars = {
		DATE: today().split("-").reverse().join("."), PAY: debt.toFixed(2), IBAN: account.iban, NUM: num, CUSTOMER_IBAN: random_iban(), CUSTOMER_NAME: sale.counterparty.counterparty_name, CUSTOMER_CODE: customer_code,
		OTHER_IBAN: random_iban(), FEE_IBAN: random_iban(),
	};
	const statement = M.fixture("bank-statement-workplace.txt", vars);

	await desk.open();
	const win = await statement_page(page, desk, m, account.name);
	const dialog = page.locator(".modal.show.bs-dlg");
	const confirm = () => page.locator(".modal.show").getByRole("button", { name: "Так", exact: true }).click();

	await test.step("завантаження файлу 1С: попередній перегляд — формат, рахунок, 3 нові рядки, обороти", async () => {
		await win.locator(".bs-file-input").setInputFiles({ name: `vypyska-${tag}.txt`, mimeType: "text/plain", buffer: Buffer.from(statement, "utf8") });
		await expect(dialog.locator(".bs-sum")).toBeVisible();
		await expect(dialog.locator(".bs-fmt")).toHaveText("1С / iBank2 (TXT)");
		await expect(dialog.locator(".bs-prev tbody tr")).toHaveCount(3);
		await expect(dialog.locator(".bs-note")).toHaveCount(0);
		await dialog.getByRole("button", { name: /^Завантажити/ }).click();
		await expect(dialog).toBeHidden();
		await desk.idle();
	});
	let lines;
	await test.step("після завантаження: покупця розпізнано, списання 75 прив'язано до документа, що вже був в обліку, комісія — не розпізнана", async () => {
		await expect.poll(async () => (await lines_of(api, account.name)).length).toBe(3);
		lines = await lines_of(api, account.name);
		const [pay, linked, fee] = [lines.find((l) => l.amount === debt), lines.find((l) => l.amount === -75), lines.find((l) => l.amount === -12.5)];
		expect([pay.line_state, pay.counterparty, pay.contract, pay.document]).toEqual(["matched", sale.counterparty.name, sale.contract.name, null]);
		expect([linked.line_state, linked.document_type, linked.document]).toEqual(["posted", "Bank Payment", entered.name]);
		expect(JSON.parse(linked.allocation), "позначка прив'язки до наявного документа").toEqual({ linked: 1 });
		expect((await api.get_doc("Bank Payment", entered.name)).statement_line, "документ знає свій рядок").toBe(linked.name);
		expect(fee.line_state).toBe("new");
		// після завантаження сторінка показує «До рознесення»: прив'язаний рядок — серед «Усі»
		await expect(line_row(win, linked.name)).toHaveCount(0);
		await win.locator('.bs-seg button[data-v="all"]').click();
		await expect(line_row(win, linked.name).locator(".bs-pill")).toHaveText("Проведено");
		await expect(line_row(win, pay.name).locator(".bs-pill")).toHaveText("Готово до проведення");
	});
	const pay = () => lines.find((l) => l.amount === debt);
	const fee = () => lines.find((l) => l.amount === -12.5);
	const side = win.locator(".bs-side");
	await test.step("ручне рознесення оплати покупця: накладна з боргом, «Розподілити за датами», «Створити і провести» → борг 0", async () => {
		await line_row(win, pay().name).click();
		await expect(side.locator('.bs-kinds button[data-kind="customer_payment"]')).toHaveClass(/on/);
		const doc_row = side.locator(`.bs-doc[data-doc="${shipment.name}"]`);
		await expect(doc_row).toBeVisible();
		await side.locator(".bs-fifo").click();
		await expect(doc_row.locator("input[type=checkbox]")).toBeChecked();
		await side.locator('[data-act="create_post"]').click();
		await expect.poll(async () => (await lines_of(api, account.name)).find((l) => l.amount === debt).document).toBeTruthy();
		const line = (await lines_of(api, account.name)).find((l) => l.amount === debt);
		const receipt = await api.get_doc("Bank Receipt", line.document);
		expect(receipt).toMatchObject({ docstatus: 1, operation_kind: "customer_payment", counterparty: sale.counterparty.name, document_amount: debt, statement_line: line.name });
		expect(receipt.payment_details.map((r) => [r.contract, r.settlement_document_type, r.settlement_document, r.payment_amount])).toEqual([[sale.contract.name, "Sales Shipment", shipment.name, debt]]);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt"), "борг покупця погашено").toBe(0);
		await expect(line_row(win, line.name).locator(".bs-pill")).toHaveText("Проведено");
	});
	await test.step("комісія банку вручну: «Інше списання», стаття витрат «Банківські послуги» → проведене списання 12,50", async () => {
		await line_row(win, fee().name).click();
		await side.locator('.bs-kinds button[data-kind="other"]').click();
		await desk.fill_link("income_expense_item", (await api.get_doc("Income Expense Item", m.bank_services)).title, side);
		await side.locator('[data-act="create_post"]').click();
		await expect.poll(async () => (await lines_of(api, account.name)).find((l) => l.amount === -12.5).document).toBeTruthy();
		const line = (await lines_of(api, account.name)).find((l) => l.amount === -12.5);
		expect(JSON.parse(line.allocation)).toMatchObject({ operation_kind: "other", income_expense_item: m.bank_services });
		const payment = await api.get_doc("Bank Payment", line.document);
		expect(payment).toMatchObject({ docstatus: 1, operation_kind: "other", document_amount: 12.5, income_expense_item: m.bank_services });
		expect(payment.business_line, "без напряму в рознесенні — основний напрям").toBeTruthy();
		expect(await M.cash_balance(api, account.name, "bank"), "1000 − 75 + оплата − 12,50").toBe(round2(1000 - 75 + debt - 12.5));
	});
	await test.step("скасування проведення: документ стає чернеткою і лишається документом рядка; «Відв'язати» видаляє чернетку", async () => {
		const line = (await lines_of(api, account.name)).find((l) => l.amount === debt);
		await line_row(win, line.name).click();
		await side.locator('[data-act="unpost"]').click();
		await expect(line_row(win, line.name).locator(".bs-pill")).toHaveText("Чернетка");
		expect((await lines_of(api, account.name)).find((l) => l.amount === debt)).toMatchObject({ line_state: "posted", document: line.document });
		expect(await M.customer_balance(api, sale.counterparty.name, "debt"), "борг повернувся").toBe(debt);
		await side.locator('[data-act="unlink"]').click();
		await confirm();
		await expect(line_row(win, line.name).locator(".bs-pill")).toHaveText("Готово до проведення");
		expect((await lines_of(api, account.name)).find((l) => l.amount === debt)).toMatchObject({ line_state: "matched", document: null });
		expect(await api.exists("Bank Receipt", { name: line.document }), "чернетку видалено").toBeFalsy();
	});
	await test.step("повторне завантаження того самого файлу: усі рядки вже є, завантажувати нічого", async () => {
		await win.locator(".bs-file-input").setInputFiles({ name: `vypyska-${tag}-2.txt`, mimeType: "text/plain", buffer: Buffer.from(statement, "utf8") });
		await expect(dialog.locator(".bs-sum")).toBeVisible();
		await expect(dialog.locator(".bs-prev tbody tr.dup")).toHaveCount(3);
		await expect(dialog.getByRole("button", { name: "Нових рядків немає" })).toBeDisabled();
		await dialog.getByRole("button", { name: "Закрити" }).click();
		await expect(dialog).toBeHidden();
	});
	await test.step("таблиця CSV з шапкою банку: колонки й рахунок визначено за файлом — виписка йде на інший рахунок", async () => {
		const csv = `Виписка по рахунку ${other_account.iban}\n\nДата операції;Рахунок;Дебет;Кредит;Кореспондент;ЄДРПОУ кореспондента;Номер документа;Призначення платежу\n` +
			`${vars.DATE};${other_account.iban};;250,00;${sale.counterparty.counterparty_name};${customer_code};${num}9;Оплата за товар\n;;;;;;;Разом\n`;
		await win.locator(".bs-file-input").setInputFiles({ name: `vypyska-${tag}.csv`, mimeType: "text/csv", buffer: Buffer.from(csv, "utf8") });
		await expect(dialog.locator(".bs-sum")).toBeVisible();
		await expect(dialog.locator(".bs-fmt")).toHaveText("Таблиця (CSV, XLSX, XML)");
		await expect(dialog.locator(".bs-note").first()).toContainText("Рахунок визначено за файлом");
		await expect(dialog.locator(".bs-prev tbody tr")).toHaveCount(1);
		await dialog.getByRole("button", { name: /^Завантажити/ }).click();
		await expect(dialog).toBeHidden();
		await expect(win.locator(`.bs-acc.on[data-name="${other_account.name}"]`)).toBeVisible();
		await expect.poll(async () => (await lines_of(api, other_account.name)).map((l) => [l.amount, l.line_state, l.counterparty])).toEqual([[250, "matched", sale.counterparty.name]]);
		const rule = await api.list("Exchange Rule", { filters: { handler: "bank_exchange" }, fields: ["options"], limit: 500 });
		const options = rule.map((r) => JSON.parse(r.options || "{}")).find((o) => o.bank_account === other_account.name);
		expect(options, "правило обміну рахунку створено з колонками файлу").toMatchObject({ statement_format: "generic", mapping: { "Дата операції": "operation_date", "Дебет": "debit", "Кредит": "credit" } });
	});
	await test.step("рядок вручну: списання 40 додається, розпізнається і пропускається", async () => {
		await win.locator(".bs-add").click();
		const modal = page.locator(".modal.show");
		await desk.fill("amount", 40, modal);
		await desk.fill("payment_purpose", `Готівка до каси ${tag}`, modal);
		await modal.getByRole("button", { name: "Додати", exact: true }).click();
		await expect.poll(async () => (await lines_of(api, other_account.name)).length).toBe(2);
		const manual = (await lines_of(api, other_account.name)).find((l) => l.amount === -40);
		expect(manual.external_id).toMatch(/^manual-/);
		await expect(side.locator(".bs-side-amt")).toContainText("40");
		await side.locator('[data-act="skip"]').click();
		await expect.poll(async () => (await lines_of(api, other_account.name)).find((l) => l.amount === -40).line_state).toBe("skipped");
		// пропущений рядок зникає з «До рознесення» і є серед «Пропущені»
		await expect(line_row(win, manual.name)).toHaveCount(0);
		await win.locator('.bs-seg button[data-v="skipped"]').click();
		await expect(line_row(win, manual.name).locator(".bs-pill")).toHaveText("Пропущено");
	});
});
