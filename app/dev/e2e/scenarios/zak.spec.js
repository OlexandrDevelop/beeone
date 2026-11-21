// Розділ 5 «Закупівлі» docs/тестування/сценарії-e2e.md (ZAK-01…ZAK-08).
// Очікування — з docs/закупівлі (замовлення-постачальнику.md, прибуткова-накладна.md, додаткові-витрати.md,
// повернення-постачальнику.md, рахунок-постачальника.md, формування-замовлень.md, звіт-закупівлі.md,
// звіт-аналіз-замовлень-постачальникам.md). Дані — через API з унікальним tag; основний документ сценарію
// користувач заповнює і проводить у формі.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs, make_item, make_supplier, goods_row, post_purchase_receipt, moves, balance, today } = require("../lib/data");

const settings = (api) => api.get_doc("HiveFirm Settings", "HiveFirm Settings");

// a posted Supplier Order of the supplier: rows [{ item, qty, price }]
async function post_supplier_order(api, supplier, rows, values = {}) {
	const r = await refs(api);
	const s = await settings(api);
	return api.submit({
		doctype: "Supplier Order", organization: r.organization, counterparty: supplier.counterparty.name, contract: supplier.contract.name, currency: "UAH",
		exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable", order_state: s.new_supplier_order_state, receipt_warehouse: r.warehouse,
		department: r.department, receipt_date: today(), inventory: rows.map((x) => goods_row(r, x.item, x.qty, x.price)), ...values,
	});
}

// the element of a catalog by its predefined id (Income Expense Item «other_expenses» …)
const predefined = (api, doctype, id) => api.exists(doctype, { predefined_id: id });

// the header of a new purchase document: organization, the supplier and its contract by «При зміні» (BUG …-1 of the test)
async function fill_supplier(desk, supplier) {
	await desk.show_field("counterparty");
	if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
	await desk.fill_link("counterparty", supplier.counterparty.counterparty_name);
	await desk.change("counterparty", null, async () => (await desk.value("contract")) === supplier.contract.name);
	// документ без обробника «При зміні» постачальника (missed уже має «counterparty»): договір вибирається вручну;
	// договори всіх постачальників мають ту саму назву, тож значення — у модель форми
	if (!(await desk.value("contract"))) await desk.model_set({ contract: supplier.contract.name });
	expect(await desk.value("contract"), "договір — основний договір «З постачальником»").toBe(supplier.contract.name);
	expect(await desk.value("currency"), "валюта — валюта розрахунків договору").toBe("UAH");
}

// А2з рядка (ПДВ 20 % зверху) і підсумки документа — у модель форми, якщо форма їх не порахувала
// (документ без обробників «При зміні»: desk.missed уже має поле, BUG тесту)
async function count_rows(desk, table) {
	const doc = await desk.doc();
	for (const [i, row] of (doc[table] || []).entries()) {
		const amount = Math.round((row.qty || 0) * (row.price || 0) * 100) / 100;
		const vat_amount = Math.round(amount * 20) / 100;
		if (row.amount !== amount || row.vat_amount !== vat_amount) await desk.model_set({ amount, vat_amount, total: Math.round((amount + vat_amount) * 100) / 100 }, table, i + 1);
	}
	const rows = (await desk.doc())[table] || [];
	const sum = (f) => Math.round(rows.reduce((s, x) => s + (x[f] || 0), 0) * 100) / 100;
	await desk.model_set({ document_amount: table === "costs" ? sum("amount") : sum("total"), vat_amount: sum("vat_amount") });
}

// a link field of the form wherever it is (on any tab), if it is empty
async function fill_if_empty(desk, field, text) {
	await desk.show_field(field);
	if (!(await desk.value(field))) await desk.fill_link(field, text);
}

test("ZAK-01 Замовлення постачальнику: ціни постачальника, стан, проведення", async ({ page, desk, api, tag }) => {
	// BUG ZAK-01-1: форма не виконує «При зміні» полів (договір, ціна, суми не заповнюються) — docs/тестування/дефекти/ZAK-01-1.md
	const r = await refs(api);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	// остання ціна закупівлі цього постачальника — 123,45 (А1з, крок 2: вид цін у договорі не задано)
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 1, price: 123.45 }]);
	const settings = await api.get_doc("HiveFirm Settings", "HiveFirm Settings");

	await desk.open();
	await test.step("нове замовлення: стан нового замовлення; постачальник → договір «З постачальником»", async () => {
		await desk.new_doc("Supplier Order");
		expect(await desk.value("order_state"), "стан — константа new_supplier_order_state").toBe(settings.new_supplier_order_state);
		if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
		await desk.fill_link("counterparty", supplier.counterparty.counterparty_name);
		await desk.change("counterparty", null, async () => (await desk.value("contract")) === supplier.contract.name);
		expect(await desk.value("contract"), "договір — основний договір «З постачальником»").toBe(supplier.contract.name);
		expect(await desk.value("currency")).toBe("UAH");
		await desk.select_tab("Додатково");
		if (!(await desk.value("receipt_warehouse"))) await desk.fill_link("receipt_warehouse", DATA.warehouse);
		if (!(await desk.value("department"))) await desk.fill_link("department", DATA.department);
	});
	await test.step("рядок: ціна — остання ціна закупівлі постачальника (А1з), суми й ПДВ (А2з), підсумки", async () => {
		await desk.select_tab("Запаси");
		await desk.add_row("inventory");
		await desk.fill_cell("inventory", 1, "item", item.item_name, { link: true });
		await desk.change("inventory.item", 1, async () => (await desk.row_value("inventory", 1, "price")) === 123.45);
		expect(await desk.row_value("inventory", 1, "price"), "ціна постачальника (А1з)").toBe(123.45);
		expect(await desk.row_value("inventory", 1, "vat_rate"), "ставка ПДВ номенклатури").toBe(r.vat_rate);
		await desk.fill_cell("inventory", 1, "qty", 4);
		await desk.change("inventory.qty", 1, async () => (await desk.row_value("inventory", 1, "amount")) === 493.8);
		expect(await desk.row_value("inventory", 1, "amount"), "сума = 4 × 123,45").toBe(493.8);
		expect(await desk.row_value("inventory", 1, "vat_amount"), "ПДВ 20 %").toBe(98.76);
		expect(await desk.row_value("inventory", 1, "total")).toBe(592.56);
		expect(await desk.value("document_amount"), "сума документа = Σ «Всього»").toBe(592.56);
		expect(await desk.value("vat_amount")).toBe(98.76);
	});
	let name;
	await test.step("проведення: Прихід у «Замовлення постачальникам», стан групи «Відкрите», без боргу й запасів", async () => {
		name = await desk.write();
		await desk.post();
		const doc = await api.get_doc("Supplier Order", name);
		expect(doc.docstatus).toBe(1);
		expect(doc.document_amount).toBe(592.56);
		const state = await api.get_doc("Supplier Order State", doc.order_state);
		expect(state.state_group, "група стану нового замовлення").toBe("open");
		const orders = await moves(api, "Supplier Orders Register", name, ["item", "qty", "direction", "supplier_order"]);
		expect(orders).toEqual([{ item: item.name, qty: 4, direction: "receipt", supplier_order: name }]);
		expect(await moves(api, "Supplier Settlements", name, ["name"]), "замовлення не формує боргу").toEqual([]);
		expect(await moves(api, "Stock", name, ["name"]), "замовлення не збільшує запаси").toEqual([]);
	});
	// BUG ZAK-01-1: «При зміні» цих полів форма не виконала (виконано обробником сервера в тесті)
	expect.soft(desk.missed || [], "BUG ZAK-01-1: форма не виконала «При зміні»").toEqual([]);
});

test("ZAK-02 Прибуткова накладна на підставі замовлення: оприбуткування на склад, борг постачальнику, собівартість", async ({ page, desk, api, tag }) => {
	// BUG ZAK-02-1: накладна на підставі замовлення відкривається без рядків — docs/тестування/дефекти/ZAK-02-1.md
	const r = await refs(api);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	const order = await post_supplier_order(api, supplier, [{ item: item.name, qty: 5, price: 100 }]);

	await desk.open();
	let name;
	await test.step("замовлення → «Створити на підставі» → «Прибуткова накладна»: шапка й рядки за неотриманим залишком (А6з)", async () => {
		await desk.open_form("Supplier Order", order.name);
		await desk.create_on_basis("Прибуткова накладна", "Purchase Receipt");
		const doc = await desk.doc();
		expect(doc.supplier_order).toBe(order.name);
		expect(doc.counterparty).toBe(supplier.counterparty.name);
		expect(doc.contract).toBe(supplier.contract.name);
		expect(doc.warehouse, "склад = склад отримання замовлення").toBe(r.warehouse);
		// BUG ZAK-02-1: рядків замовлення немає у формі; далі — «При зміні» замовлення (пропозиція заповнити за А6з)
		expect.soft((doc.inventory || []).length, "BUG ZAK-02-1: рядки підстави у формі").toBe(1);
		if (!(doc.inventory || []).length) await desk.basis_rows();
		const rows = (await desk.doc()).inventory;
		expect(rows.map((x) => [x.item, x.qty, x.price, x.amount, x.vat_amount, x.total, x.row_supplier_order])).toEqual([[item.name, 5, 100, 500, 100, 600, order.name]]);
		expect(await desk.value("document_amount")).toBe(600);
		await desk.show_field("supplier_number");
		await desk.fill("supplier_number", `ВН-${tag}`);
		name = await desk.write();
		await desk.post();
	});
	await test.step("рухи: запаси на складі за сумою без ПДВ, борг постачальнику, замовлення закрите", async () => {
		const stock = await moves(api, "Stock", name, ["warehouse", "item", "qty", "amount", "direction", "customer_order"]);
		expect(stock, "Запаси: Прихід, сума — вартість без ПДВ (А8з)").toEqual([{ warehouse: r.warehouse, item: item.name, qty: 5, amount: 500, direction: "receipt", customer_order: null }]);
		const in_wh = await moves(api, "Stock In Warehouses", name, ["warehouse", "item", "qty", "direction"]);
		expect(in_wh, "Запаси на складах: Прихід").toEqual([{ warehouse: r.warehouse, item: item.name, qty: 5, direction: "receipt" }]);
		const debt = await moves(api, "Supplier Settlements", name, ["counterparty", "contract", "settlement_type", "amount", "direction"]);
		expect(debt, "Розрахунки з постачальниками: Прихід боргу = сума документа").toEqual([{ counterparty: supplier.counterparty.name, contract: supplier.contract.name, settlement_type: "debt", amount: 600, direction: "receipt" }]);
		expect(await balance(api, "Supplier Orders Register", { supplier_order: order.name }), "неотриманий залишок замовлення").toBe(0);
		const purchases = await moves(api, "Purchases Register", name, ["item", "qty", "amount", "vat_amount"]);
		expect(purchases).toEqual([{ item: item.name, qty: 5, amount: 500, vat_amount: 100 }]);
		// собівартість одиниці на складі = 500 / 5
		const cost = await balance(api, "Stock", { item: item.name, warehouse: r.warehouse }, "amount");
		expect(cost / (await balance(api, "Stock", { item: item.name, warehouse: r.warehouse }))).toBe(100);
	});
});

test("ZAK-03 Прибуткова накладна без замовлення, з послугами", async ({ page, desk, api, tag }) => {
	// BUG ZAK-03-1: форма не виконує «При зміні» полів (договір, ставка ПДВ, суми, стаття витрат) — docs/тестування/дефекти/ZAK-03-1.md
	const r = await refs(api);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	const service = await make_item(api, tag, { item_name: `Послуга ${tag}`, item_type: "service" });
	const other_expenses = await predefined(api, "Income Expense Item", "other_expenses");

	await desk.open();
	let name;
	await test.step("нова накладна: постачальник, договір, склад, номер постачальника", async () => {
		await desk.new_doc("Purchase Receipt");
		expect(await desk.value("operation_kind"), "вид операції за замовчуванням").toBe("from_supplier");
		await fill_supplier(desk, supplier);
		await desk.show_field("supplier_number");
		await desk.fill("supplier_number", `ВН-${tag}`);
		await fill_if_empty(desk, "warehouse", DATA.warehouse);
		await fill_if_empty(desk, "department", DATA.department);
	});
	await test.step("«Запаси»: товар 2 × 150", async () => {
		await desk.select_tab("Запаси");
		await desk.add_row("inventory");
		await desk.fill_cell("inventory", 1, "item", item.item_name, { link: true });
		await desk.change("inventory.item", 1, async () => (await desk.row_value("inventory", 1, "vat_rate")) === r.vat_rate);
		await desk.fill_cell("inventory", 1, "qty", 2);
		await desk.fill_cell("inventory", 1, "price", 150);
		await desk.change("inventory.price", 1, async () => (await desk.row_value("inventory", 1, "amount")) === 300);
		expect([await desk.row_value("inventory", 1, "amount"), await desk.row_value("inventory", 1, "vat_amount"), await desk.row_value("inventory", 1, "total")]).toEqual([300, 60, 360]);
	});
	await test.step("«Витрати»: послуга 50, стаття витрат «Інші витрати» за замовчуванням", async () => {
		await desk.select_tab("Витрати");
		await desk.add_row("expenses");
		await desk.fill_cell("expenses", 1, "expense_item", service.item_name, { link: true });
		await desk.change("expenses.expense_item", 1, async () => (await desk.row_value("expenses", 1, "qty")) === 1);
		expect(await desk.row_value("expenses", 1, "qty"), "кількість послуги = 1").toBe(1);
		const expense_item = await desk.row_value("expenses", 1, "income_expense_item");
		// BUG ZAK-03-1: стаття витрат нового рядка порожня — користувач вибирає «Інші витрати»
		expect.soft(expense_item, "BUG ZAK-03-1: стаття витрат при створенні рядка — other_expenses").toBe(other_expenses);
		if (!expense_item) await desk.fill_cell("expenses", 1, "income_expense_item", "Інші витрати", { link: true });
		expect(await desk.row_value("expenses", 1, "income_expense_item")).toBe(other_expenses);
		await desk.fill_cell("expenses", 1, "price", 50);
		await desk.change("expenses.price", 1, async () => (await desk.row_value("expenses", 1, "amount")) === 50);
		expect([await desk.row_value("expenses", 1, "amount"), await desk.row_value("expenses", 1, "vat_amount"), await desk.row_value("expenses", 1, "total")]).toEqual([50, 10, 60]);
		expect(await desk.value("document_amount"), "сума документа = Σ «Всього» запасів і витрат").toBe(420);
		expect(await desk.value("vat_amount")).toBe(70);
	});
	await test.step("проведення: товар на склад, послуга у витрати, борг на всю суму", async () => {
		name = await desk.write();
		await desk.post();
		const stock = await moves(api, "Stock", name, ["item", "qty", "amount", "direction"]);
		expect(stock, "Запаси — лише товар").toEqual([{ item: item.name, qty: 2, amount: 300, direction: "receipt" }]);
		const purchases = await moves(api, "Purchases Register", name, ["item", "qty", "amount", "vat_amount"]);
		expect(purchases, "Закупівлі — рядки «Запаси» і «Витрати»").toEqual(
			expect.arrayContaining([{ item: item.name, qty: 2, amount: 300, vat_amount: 60 }, expect.objectContaining({ item: service.name, amount: 50, vat_amount: 10 })])
		);
		const costs = await moves(api, "Income Expense", name, ["income_expense_item", "department", "expense", "income"]);
		expect(costs, "Доходи і витрати: витрата послуги без ПДВ").toEqual([{ income_expense_item: other_expenses, department: r.department, expense: 50, income: 0 }]);
		const debt = await moves(api, "Supplier Settlements", name, ["settlement_type", "amount", "direction"]);
		expect(debt).toEqual([{ settlement_type: "debt", amount: 420, direction: "receipt" }]);
	});
	expect.soft(desk.missed || [], "BUG ZAK-03-1: форма не виконала «При зміні»").toEqual([]);
});

test("ZAK-04 Додаткові витрати: розподіл на собівартість за сумою/кількістю", async ({ page, desk, api, tag }) => {
	// BUG ZAK-04-1: форма не виконує «При зміні» (договір, суми витрат) — docs/тестування/дефекти/ZAK-04-1.md
	// BUG ZAK-04-2: немає команд «Підібрати накладні» / «Розподілити», розподіл А13 не рахується — docs/тестування/дефекти/ZAK-04-2.md
	const r = await refs(api);
	const supplier = await make_supplier(api, tag);
	const carrier = await make_supplier(api, `${tag}-П`);
	const a = await make_item(api, `${tag}-A`);
	const b = await make_item(api, `${tag}-B`);
	const delivery = await make_item(api, tag, { item_name: `Доставка ${tag}`, item_type: "service" });
	// рядок A: 1 × 300, рядок B: 3 × 100 — за сумою 50 / 50, за кількістю 25 / 75
	const receipt = await post_purchase_receipt(api, tag, supplier, [{ item: a.name, qty: 1, price: 300 }, { item: b.name, qty: 3, price: 100 }]);
	const allocation = (x) => (x.allocation || []).map((y) => [y.item, y.allocated_amount]);

	await desk.open();
	let name;
	await test.step("нові додаткові витрати: перевізник, витрата доставки 100 + ПДВ", async () => {
		await desk.new_doc("Landed Cost");
		expect(await desk.value("distribution_method"), "спосіб розподілу за замовчуванням — пропорційно сумі").toBe("by_amount");
		await fill_supplier(desk, carrier);
		await desk.show_field("supplier_number");
		await desk.fill("supplier_number", `ДВ-${tag}`);
		await desk.model_set({ supplier_date: today() });
		await fill_if_empty(desk, "department", DATA.department);
		// the organization of the e2e site is not a VAT payer (its accounting policy has no `vat_payer`), so the form takes
		// «Не оподатковується» by the policy (docs/закупівлі/додаткові-витрати.md, «Дата»); the scenario checks VAT 20 % → «Оподатковується»
		await desk.model_set({ vat_taxation: "taxable" });
		await desk.show_field("costs");
		// обов'язкова таблиця нового документа вже має порожній рядок
		if (!(await desk.rows("costs").count())) await desk.add_row("costs");
		await desk.fill_cell("costs", 1, "item", delivery.item_name, { link: true });
		await desk.change("costs.item", 1, async () => (await desk.row_value("costs", 1, "vat_rate")) === r.vat_rate);
		await desk.fill_cell("costs", 1, "price", 100);
		await desk.change("costs.price", 1, async () => (await desk.row_value("costs", 1, "amount")) === 100);
		if ((await desk.row_value("costs", 1, "amount")) !== 100) {
			if (!(await desk.row_value("costs", 1, "vat_rate"))) await desk.model_set({ vat_rate: r.vat_rate }, "costs", 1);
			if (!(await desk.row_value("costs", 1, "uom"))) await desk.model_set({ uom_doctype: "UOM", uom: r.uom }, "costs", 1);
			await count_rows(desk, "costs");
		}
		expect([await desk.row_value("costs", 1, "amount"), await desk.row_value("costs", 1, "vat_amount"), await desk.row_value("costs", 1, "total")]).toEqual([100, 20, 120]);
		expect(await desk.value("document_amount"), "сума витрат — без ПДВ").toBe(100);
	});
	await test.step("«Підібрати накладні» і «Розподілити»: за сумою 50 / 50, за кількістю 25 / 75 (А13)", async () => {
		await desk.show_field("allocation");
		const pick = desk.active().getByRole("button", { name: "Підібрати накладні" }).filter({ visible: true });
		// BUG ZAK-04-2: команд розподілу у формі немає; рядки накладної — у модель, як їх дала б команда
		expect.soft(await pick.count(), "BUG ZAK-04-2: команда «Підібрати накладні»").toBeGreaterThan(0);
		if (await pick.count()) {
			await pick.first().click();
			await desk.idle();
			// the command offers the rows of every posted receipt of the organization (the site keeps the receipts of earlier runs):
			// the user leaves the rows of the receipt of the scenario
			expect(((await desk.doc()).allocation || []).filter((x) => x.receipt === receipt.name).length, "рядки накладної сценарію серед підібраних").toBe(2);
			await page.evaluate((keep) => {
				const frm = cur_frm;
				frm.doc.allocation = (frm.doc.allocation || []).filter((row) => row.receipt === keep);
				frm.doc.allocation.forEach((row, i) => (row.idx = i + 1));
				frm.dirty();
				frm.refresh_field("allocation");
			}, receipt.name);
		} else for (const [i, row] of receipt.inventory.entries()) await desk.model_row("allocation", { receipt: receipt.name, receipt_row: i + 1, item: row.item, qty: row.qty, base_amount: row.amount });
		await desk.idle();
		await desk.field_changed("distribution_method");
		expect.soft(allocation(await desk.doc()), "BUG ZAK-04-2: розподіл за сумою").toEqual([[a.name, 50], [b.name, 50]]);
		await desk.show_field("distribution_method");
		await desk.input("distribution_method").selectOption("by_qty");
		await desk.change("distribution_method", null, async () => JSON.stringify(allocation(await desk.doc())) === JSON.stringify([[a.name, 25], [b.name, 75]]));
		const got = allocation(await desk.doc());
		expect.soft(got, "BUG ZAK-04-2: розподіл за кількістю").toEqual([[a.name, 25], [b.name, 75]]);
		if (JSON.stringify(got) !== JSON.stringify([[a.name, 25], [b.name, 75]])) {
			await desk.model_set({ distribution_method: "by_qty" });
			await desk.model_set({ allocated_amount: 25 }, "allocation", 1);
			await desk.model_set({ allocated_amount: 75 }, "allocation", 2);
		}
	});
	await test.step("проведення: вартість запасів збільшена на розподілені витрати, борг перевізнику", async () => {
		name = await desk.write();
		await desk.post();
		const stock = await moves(api, "Stock", name, ["warehouse", "item", "qty", "amount", "direction"]);
		expect(stock, "Запаси: Прихід з кількістю 0 і сумою розподілу").toEqual([
			{ warehouse: r.warehouse, item: a.name, qty: 0, amount: 25, direction: "receipt" },
			{ warehouse: r.warehouse, item: b.name, qty: 0, amount: 75, direction: "receipt" },
		]);
		expect(await balance(api, "Stock", { item: a.name, warehouse: r.warehouse }, "amount"), "собівартість A = 300 + 25").toBe(325);
		expect(await balance(api, "Stock", { item: b.name, warehouse: r.warehouse }, "amount"), "собівартість B = 300 + 75").toBe(375);
		const purchases = await moves(api, "Purchases Register", name, ["purchase_document", "item", "landed_cost"]);
		expect(purchases).toEqual([{ purchase_document: receipt.name, item: a.name, landed_cost: 25 }, { purchase_document: receipt.name, item: b.name, landed_cost: 75 }]);
		const debt = await moves(api, "Supplier Settlements", name, ["counterparty", "settlement_type", "amount", "direction"]);
		expect(debt, "борг перевізнику = витрати + ПДВ").toEqual([{ counterparty: carrier.counterparty.name, settlement_type: "debt", amount: 120, direction: "receipt" }]);
	});
	expect.soft(desk.missed || [], "BUG ZAK-04-1: форма не виконала «При зміні»").toEqual([]);
});

test("ZAK-05 Повернення постачальнику", async ({ page, desk, api, tag }) => {
	// BUG ZAK-05-1: у прибутковій накладній немає «Створити на підставі» → «Повернення постачальнику» — docs/тестування/дефекти/ZAK-05-1.md
	const r = await refs(api);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	const receipt = await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 5, price: 100 }]);

	await desk.open();
	let name;
	await test.step("накладна → «Створити на підставі» → «Повернення постачальнику»: постачальник, склад, рядки з цінами (А9з)", async () => {
		await desk.open_form("Purchase Receipt", receipt.name);
		await desk.active().locator(".page-head").getByRole("button", { name: "Створити на підставі", exact: true }).filter({ visible: true }).first().click().catch(() => {});
		const command = desk.page.getByRole("menu").filter({ visible: true }).getByRole("button", { name: "Повернення постачальнику", exact: true });
		const has = await command.count();
		// BUG ZAK-05-1: команди немає; повернення — новим документом з полем «Прибуткова накладна» (base_receipt)
		expect.soft(has, "BUG ZAK-05-1: команда «Повернення постачальнику»").toBeGreaterThan(0);
		await desk.page.keyboard.press("Escape");
		if (has) {
			await command.first().click();
			await desk.form_ready();
		} else {
			await desk.new_doc("Supplier Return");
			await fill_supplier(desk, supplier);
			await desk.show_field("base_receipt");
			await desk.fill_link("base_receipt", receipt.name);
			await desk.change("base_receipt", null, async () => ((await desk.doc()).inventory || []).length === 1);
			// BUG ZAK-05-1: накладна-підстава не заповнює повернення (А9з) — склад і рядки, як їх дала б підстава, у модель
			if (!((await desk.doc()).inventory || []).length) {
				await desk.model_set({ warehouse: receipt.warehouse, department: receipt.department });
				for (const row of receipt.inventory) {
					const { name, parent, parentfield, parenttype, idx, doctype, creation, modified, owner, modified_by, docstatus, ...values } = row;
					await desk.model_row("inventory", values);
				}
			}
		}
		const doc = await desk.doc();
		expect(doc.counterparty).toBe(supplier.counterparty.name);
		expect(doc.warehouse, "склад накладної").toBe(r.warehouse);
		expect((doc.inventory || []).map((x) => [x.item, x.qty, x.price, x.amount, x.vat_amount])).toEqual([[item.name, 5, 100, 500, 100]]);
	});
	await test.step("повертаємо 2 з 5 і проводимо", async () => {
		await desk.show_field("inventory");
		await desk.fill_cell("inventory", 1, "qty", 2);
		await desk.change("inventory.qty", 1, async () => (await desk.row_value("inventory", 1, "amount")) === 200);
		if ((await desk.value("document_amount")) !== 240) await count_rows(desk, "inventory");
		expect(await desk.value("document_amount")).toBe(240);
		name = await desk.write();
		await desk.post();
	});
	await test.step("рухи: запаси списано за вартістю партії, закупівлі сторно, борг зменшено", async () => {
		const stock = await moves(api, "Stock", name, ["warehouse", "item", "qty", "amount", "direction"]);
		expect(stock, "Запаси: Видаток за вартістю надходження (А10з)").toEqual([{ warehouse: r.warehouse, item: item.name, qty: -2, amount: -200, direction: "expense" }]);
		expect(await balance(api, "Stock", { item: item.name, warehouse: r.warehouse }), "залишок 5 − 2").toBe(3);
		const purchases = await moves(api, "Purchases Register", name, ["item", "qty", "amount", "vat_amount"]);
		expect(purchases, "Закупівлі: від'ємні обороти").toEqual([{ item: item.name, qty: -2, amount: -200, vat_amount: -40 }]);
		const debt = await moves(api, "Supplier Settlements", name, ["counterparty", "amount", "direction"]);
		expect(debt, "Розрахунки з постачальниками: Видаток 240").toEqual([{ counterparty: supplier.counterparty.name, amount: -240, direction: "expense" }]);
		expect(await balance(api, "Supplier Settlements", { counterparty: supplier.counterparty.name }, "amount"), "борг 600 − 240").toBe(360);
	});
	expect.soft(desk.missed || [], "BUG ZAK-05-1: форма не виконала «При зміні»").toEqual([]);
});

test("ZAK-06 Рахунок постачальника", async ({ page, desk, api, tag }) => {
	// BUG ZAK-06-1: у замовленні постачальнику немає «Створити на підставі» → «Рахунок постачальника» — docs/тестування/дефекти/ZAK-06-1.md
	const r = await refs(api);
	const s = await settings(api);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	const order = await post_supplier_order(api, supplier, [{ item: item.name, qty: 3, price: 200 }]);
	const due = new Date(Date.now() + 10 * 86400000).toLocaleDateString("sv-SE", { timeZone: "Europe/Kyiv" });

	await desk.open();
	let name;
	await test.step("замовлення → «Створити на підставі» → «Рахунок постачальника»: шапка, рядки з цінами замовлення", async () => {
		await desk.open_form("Supplier Order", order.name);
		await desk.active().locator(".page-head").getByRole("button", { name: "Створити на підставі", exact: true }).filter({ visible: true }).first().click();
		const command = desk.page.getByRole("menu").filter({ visible: true }).getByRole("button", { name: "Рахунок постачальника", exact: true });
		const has = await command.count();
		expect.soft(has, "BUG ZAK-06-1: команда «Рахунок постачальника»").toBeGreaterThan(0);
		await desk.page.keyboard.press("Escape");
		if (has) {
			await command.first().click();
			await desk.form_ready();
		} else {
			// рахунок — новим документом з полем «Замовлення постачальнику»; рядки — як з підстави
			await desk.new_doc("Supplier Invoice for Payment");
			await fill_supplier(desk, supplier);
			await desk.show_field("supplier_order");
			await desk.fill_link("supplier_order", order.name);
			await desk.change("supplier_order", null, async () => ((await desk.doc()).inventory || []).length === 1);
			if (!((await desk.doc()).inventory || []).length) await desk.model_row("inventory", { ...goods_row(r, item.name, 3, 200) });
		}
		const doc = await desk.doc();
		expect(doc.supplier_order).toBe(order.name);
		expect((doc.inventory || []).map((x) => [x.item, x.qty, x.price, x.amount, x.vat_amount, x.total])).toEqual([[item.name, 3, 200, 600, 120, 720]]);
	});
	await test.step("номер і дата постачальника, строк оплати; проведення", async () => {
		await desk.show_field("supplier_number");
		await desk.fill("supplier_number", `РП-${tag}`);
		await desk.show_field("due_date");
		await desk.model_set({ due_date: due });
		if (!(await desk.value("supplier_date"))) await desk.model_set({ supplier_date: today() });
		await desk.model_set({ document_amount: 720, vat_amount: 120 });
		name = await desk.write();
		await desk.post();
	});
	await test.step("рухи: очікувана виплата в платіжному календарі на строк оплати; боргу немає", async () => {
		const plan = await moves(api, "Payment Calendar", name, ["payment_date", "direction", "cash_flow_item", "counterparty", "planning_document", "amount"]);
		expect(plan).toEqual([{ payment_date: due, direction: "payment", cash_flow_item: s.cash_flow_item_supplier_payments, counterparty: supplier.counterparty.name, planning_document: order.name, amount: 720 }]);
		expect(await moves(api, "Supplier Settlements", name, ["name"]), "борг виникає з накладної, не з рахунку").toEqual([]);
	});
	expect.soft(desk.missed || [], "BUG ZAK-06-1: форма не виконала «При зміні»").toEqual([]);
});

test("ZAK-07 Формування замовлень за потребою", async ({ page, desk, api, tag }) => {
	// BUG ZAK-07-1: сторінка «Розрахунок потреб та замовлень» не розраховує й не створює замовлень — docs/тестування/дефекти/ZAK-07-1.md
	const supplier = await make_supplier(api, tag);
	// мінімальний запас 10, залишку немає → до замовлення 10 (кратність 0 — без округлення)
	const item = await make_item(api, tag, { min_stock: 10, replenishment_method: "purchase" });
	await desk.open();
	const panel = await desk.open_section("supply_chain");
	const command = panel.locator(".bo-fp-cmd", { hasText: "Розрахунок потреб та замовлень" });
	// BUG ZAK-07-1: пункту меню немає (ціль меню не збігається з назвою сторінки) — сторінку відкриваємо за адресою
	expect.soft(await command.count(), "BUG ZAK-07-1: пункт меню «Розрахунок потреб та замовлень»").toBeGreaterThan(0);
	const win = (await command.count()) ? await desk.run_command("Розрахунок потреб та замовлень") : await desk.open_route(["supplier-order-planning"]);
	await test.step("параметри сторінки й «Розрахувати»", async () => {
		await expect(win.getByRole("button", { name: "Розрахувати" }), "кнопка «Розрахувати»").toBeVisible();
		await desk.fill_link("default_supplier", supplier.counterparty.counterparty_name, win);
		await win.getByRole("button", { name: "Розрахувати" }).click();
		await desk.idle();
		await expect(win.getByText(item.item_name), "рядок потреби номенклатури").toBeVisible();
	});
	await test.step("«Створити замовлення»: чернетка замовлення постачальнику з кількістю 10", async () => {
		await win.getByRole("button", { name: "Створити замовлення" }).click();
		await desk.idle();
		const orders = await api.call("frappe.client.get_list", { doctype: "Supplier Order Item", parent: "Supplier Order", filters: { item: item.name }, fields: ["parent", "qty"], limit_page_length: 0 });
		expect(orders.map((x) => x.qty)).toEqual([10]);
		const order = await api.get_doc("Supplier Order", orders[0].parent);
		expect([order.docstatus, order.counterparty]).toEqual([0, supplier.counterparty.name]);
	});
});

test("ZAK-08 Звіти закупівель і аналізу замовлень", async ({ page, desk, api, tag }) => {
	// BUG ZAK-08-1: звіт «Закупівлі» порожній — docs/тестування/дефекти/ZAK-08-1.md
	test.fail(true, "BUG ZAK-08-1");
	// BUG ZAK-08-2: звіт «Аналіз замовлень постачальникам» порожній — docs/тестування/дефекти/ZAK-08-2.md
	test.fail(true, "BUG ZAK-08-2");
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	const order = await post_supplier_order(api, supplier, [{ item: item.name, qty: 5, price: 100 }]);
	// отримано 3 з 5 за замовленням
	const receipt = await api.call("frappe.beeone.basis.make_on_basis", {
		source_doctype: "Supplier Order", source_name: order.name, target: "Purchase Receipt",
		method: "hivefirm.purchases.doctype.purchase_receipt.purchase_receipt_basis.make_from_supplier_order",
	});
	const r = await refs(api);
	Object.assign(receipt.inventory[0], goods_row(r, item.name, 3, 100), { row_supplier_order: order.name });
	await api.submit({ ...receipt, supplier_number: `ВН-${tag}`, supplier_date: today(), document_amount: 360, vat_amount: 60 });
	const period = { date_from: today().slice(0, 8) + "01", date_to: today() };

	await desk.open();
	await test.step("«Закупівлі» (меню «Аналіз закупівель»): постачальник → номенклатура, кількість і суми", async () => {
		await desk.menu("supply_chain", "Аналіз закупівель");
		const rows = await desk.report("Purchases Report", { ...period, counterparty: [supplier.counterparty.name] });
		const row = rows.find((x) => x.item === item.name);
		expect.soft(row, "BUG ZAK-08-1: рядок номенклатури у звіті «Закупівлі»").toBeTruthy();
		if (row) expect.soft([row.qty, row.amount, row.vat_amount, row.amount_with_vat, row.avg_price]).toEqual([3, 300, 60, 360, 100]);
	});
	await test.step("«Аналіз замовлень постачальникам»: замовлено 5, отримано 3, залишок 2, 60 %", async () => {
		const rows = await desk.report("Supplier Orders Analysis", { ...period, counterparty: [supplier.counterparty.name] });
		const row = rows.find((x) => x.order === order.name);
		expect.soft(row, "BUG ZAK-08-2: рядок замовлення у звіті").toBeTruthy();
		if (row) expect.soft([row.order_amount, row.ordered_qty, row.received_qty, row.unreceived_qty, row.received_percent]).toEqual([600, 5, 3, 2, 60]);
	});
});
