// Розділ 6 «Склад» docs/тестування/сценарії-e2e.md (SKL-01…SKL-09).
// Очікування — з docs/склад (переміщення-запасів.md, оприбуткування-запасів.md, списання-запасів.md,
// інвентаризація-запасів.md, прибутковий-ордер.md, видатковий-ордер.md, резервування-запасів.md, комірки.md,
// звіт-залишки-запасів.md, звіт-запаси-на-складах.md, звіт-резерви.md), docs/компанія/облікова-політика.md і
// docs/продажі/звіт-валовий-прибуток.md. Дані — через API з унікальним tag; основний документ сценарію користувач
// заповнює і проводить у формі.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs, make_item, make_contract, make_supplier, make_warehouse, make_customer_order, make_organization, post_purchase_receipt, post_sales_shipment, moves, balance, today } = require("../lib/data");

const settings = (api) => api.get_doc("HiveFirm Settings", "HiveFirm Settings");

// the element of a catalog by its predefined id (Income Expense Item «surplus_income» …)
const predefined = (api, doctype, id) => api.exists(doctype, { predefined_id: id });

// a link field of the form wherever it is (on any tab), if it is empty
async function fill_if_empty(desk, field, text) {
	// The organization is hidden in single-organization mode (docs/склад/переміщення-запасів.md:117).
	if (await desk.value(field)) return;
	await desk.show_field(field);
	await desk.fill_link(field, text);
}

// a goods row of a warehouse document: the item from the list of the cell and the quantity; «При зміні» of the item
// gives the unit (desk.change notes a missed handler; the unit then goes into the model as the user would pick it)
async function goods(desk, table, idx, item, qty) {
	await desk.show_field(table);
	if ((await desk.rows(table).count()) < idx) await desk.add_row(table);
	await desk.fill_cell(table, idx, "item", item.item_name, { link: true });
	await desk.change(`${table}.item`, idx, async () => !!(await desk.row_value(table, idx, "uom")));
	if (!(await desk.row_value(table, idx, "uom"))) await desk.model_set({ uom_doctype: "UOM", uom: item.stock_uom }, table, idx);
	if (qty !== undefined) await desk.fill_cell(table, idx, "qty", qty);
}

// a link field of the form (on any tab): the user picks the value whatever the default is
async function pick(desk, field, text) {
	await desk.show_field(field);
	await desk.fill_link(field, text);
}

// the end of a scenario that switched an option on: its documents are cancelled (the newest first), so that the option
// can be switched off again (an option with balances or open orders cannot be), then the option is restored
async function restore_option(admin, made, values) {
	for (const [doctype, name] of [...made].reverse()) await admin.call("frappe.client.cancel", { doctype, name }).catch(() => {});
	await admin.update("HiveFirm Settings", "HiveFirm Settings", values).catch((e) => console.warn(`не вдалося повернути ${JSON.stringify(values)}: ${e.message}`));
}

// the row number of an item in a table of the form
async function row_of(desk, table, item) {
	return ((await desk.doc())[table] || []).findIndex((x) => x.item === item.name) + 1;
}

// the movements of a document sorted for a comparison: by direction, then warehouse/bin
function sorted(rows) {
	return [...rows].sort((a, b) => `${a.direction}${a.warehouse || ""}${a.bin || ""}${a.customer_order || ""}`.localeCompare(`${b.direction}${b.warehouse || ""}${b.bin || ""}${b.customer_order || ""}`));
}

test("SKL-01 Переміщення між складами: залишки обох складів, собівартість переходить", async ({ page, desk, api, tag }) => {
	// BUG SKL-01-1: форма не виконує «При зміні» номенклатури (одиниця виміру) — docs/тестування/дефекти/SKL-01-1.md
	test.fail(true, "BUG SKL-01-1");
	const r = await refs(api);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	const target = await make_warehouse(api, tag);
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 4, price: 100 }]);

	await desk.open();
	let name;
	await test.step("нове переміщення «Між складами»: 3 з «Склад E2E» на новий склад", async () => {
		await desk.new_doc("Stock Transfer");
		expect(await desk.value("operation_kind"), "вид операції за замовчуванням").toBe("between_warehouses");
		await fill_if_empty(desk, "organization", DATA.organization);
		await desk.fill_link("warehouse_from", DATA.warehouse);
		await desk.fill_link("warehouse_to", target.title);
		await goods(desk, "inventory", 1, item, 3);
		name = await desk.write();
		await desk.post();
	});
	await test.step("рухи: Видаток зі складу-відправника і Прихід на склад-отримувач з тією самою вартістю (А15)", async () => {
		const stock = await moves(api, "Stock", name, ["warehouse", "item", "qty", "amount", "direction"]);
		expect(sorted(stock)).toEqual(sorted([
			{ warehouse: r.warehouse, item: item.name, qty: -3, amount: -300, direction: "expense" },
			{ warehouse: target.name, item: item.name, qty: 3, amount: 300, direction: "receipt" },
		]));
		const in_wh = await moves(api, "Stock In Warehouses", name, ["warehouse", "qty", "direction"]);
		expect(sorted(in_wh)).toEqual(sorted([{ warehouse: r.warehouse, qty: -3, direction: "expense" }, { warehouse: target.name, qty: 3, direction: "receipt" }]));
		expect(await balance(api, "Stock", { item: item.name, warehouse: r.warehouse }), "залишок відправника 4 − 3").toBe(1);
		expect(await balance(api, "Stock", { item: item.name, warehouse: r.warehouse }, "amount")).toBe(100);
		expect(await balance(api, "Stock", { item: item.name, warehouse: target.name }), "залишок отримувача").toBe(3);
		expect(await balance(api, "Stock", { item: item.name, warehouse: target.name }, "amount"), "собівартість переходить: 3 × 100").toBe(300);
	});
	expect.soft(desk.missed || [], "BUG SKL-01-1: форма не виконала «При зміні»").toEqual([]);
});

test("SKL-02 Оприбуткування: надлишки з ціною, дохід", async ({ page, desk, api, tag }) => {
	// BUG SKL-02-1: форма не виконує «При зміні» (стаття доходів, ціна А17, сума) — docs/тестування/дефекти/SKL-02-1.md
	test.fail(true, "BUG SKL-02-1");
	const r = await refs(api);
	const s = await settings(api);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	const surplus_income = await predefined(api, "Income Expense Item", "surplus_income");
	// собівартість залишку на складі — 80 (А17, крок 1)
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 2, price: 80 }]);

	await desk.open();
	let name;
	await test.step("нове оприбуткування «Надлишки»: стаття доходів за замовчуванням, склад, напрям діяльності", async () => {
		await desk.new_doc("Stock Surplus");
		expect(await desk.value("business_line"), "напрям діяльності — default_business_line").toBe(s.default_business_line);
		await desk.show_field("operation_kind");
		await desk.input("operation_kind").selectOption("surplus");
		await desk.change("operation_kind", null, async () => (await desk.value("income_item")) === surplus_income);
		// без обробника «При зміні» (missed) статтю доходів вибирає користувач
		if (!(await desk.value("income_item"))) await pick(desk, "income_item", "Лишки при інвентаризації");
		expect(await desk.value("income_item"), "стаття доходів для «Надлишки»").toBe(surplus_income);
		await fill_if_empty(desk, "organization", DATA.organization);
		await pick(desk, "warehouse", DATA.warehouse);
		await pick(desk, "department", DATA.department);
	});
	await test.step("рядок: ціна — собівартість залишку (А17), сума = 5 × 80", async () => {
		await goods(desk, "inventory", 1, item);
		await desk.change("inventory.item", 1, async () => (await desk.row_value("inventory", 1, "price")) === 80);
		// BUG SKL-02-1: ціна не заповнюється за А17 — користувач вводить її сам
		expect.soft(await desk.row_value("inventory", 1, "price"), "BUG SKL-02-1: ціна оприбуткування (А17)").toBe(80);
		if ((await desk.row_value("inventory", 1, "price")) !== 80) await desk.fill_cell("inventory", 1, "price", 80);
		await desk.fill_cell("inventory", 1, "qty", 5);
		await desk.change("inventory.qty", 1, async () => (await desk.row_value("inventory", 1, "amount")) === 400);
		// без обробника (missed) сума рядка й документа — у модель форми, як їх порахувала б форма
		if ((await desk.row_value("inventory", 1, "amount")) !== 400) {
			await desk.model_set({ amount: 400 }, "inventory", 1);
			await desk.model_set({ document_amount: 400 });
		}
		expect(await desk.row_value("inventory", 1, "amount")).toBe(400);
		expect(await desk.value("document_amount")).toBe(400);
		name = await desk.write();
		await desk.post();
	});
	await test.step("рухи: запаси прийшли за ціною оприбуткування, дохід статті «Лишки»", async () => {
		const stock = await moves(api, "Stock", name, ["warehouse", "item", "qty", "amount", "direction"]);
		expect(stock).toEqual([{ warehouse: r.warehouse, item: item.name, qty: 5, amount: 400, direction: "receipt" }]);
		const income = await moves(api, "Income Expense", name, ["income_expense_item", "department", "business_line", "income", "expense"]);
		expect(income, "Доходи і витрати: дохід = сума документа").toEqual([{ income_expense_item: surplus_income, department: r.department, business_line: s.default_business_line, income: 400, expense: 0 }]);
	});
	expect.soft(desk.missed || [], "BUG SKL-02-1: форма не виконала «При зміні»").toEqual([]);
});

test("SKL-03 Списання: у витрати / нестача, стаття витрат", async ({ page, desk, api, tag }) => {
	// BUG SKL-03-1: форма не виконує «При зміні» (стаття витрат за видом операції, одиниця) — docs/тестування/дефекти/SKL-03-1.md
	test.fail(true, "BUG SKL-03-1");
	const r = await refs(api);
	const s = await settings(api);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	const materials = await predefined(api, "Income Expense Item", "materials");
	const shortage = await predefined(api, "Income Expense Item", "shortage");
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 10, price: 50 }]);

	await desk.open();
	for (const c of [
		{ kind: "to_expenses", qty: 4, expense_item: materials, pick: "Матеріали" },
		{ kind: "shortage", qty: 1, expense_item: shortage },
	]) {
		await test.step(`списання «${c.kind}» ${c.qty} шт.: стаття витрат, вартість за середньою`, async () => {
			await desk.new_doc("Stock Write-off");
			await desk.show_field("operation_kind");
			if (c.kind === "to_expenses") expect(await desk.value("operation_kind"), "вид операції за замовчуванням — «На витрати»").toBe("to_expenses");
			else {
				await desk.input("operation_kind").selectOption(c.kind);
				await desk.change("operation_kind", null, async () => (await desk.value("expense_item")) === c.expense_item);
				if (!(await desk.value("expense_item"))) await pick(desk, "expense_item", "Нестачі і втрати");
				expect(await desk.value("expense_item"), "стаття витрат для «Нестача»").toBe(c.expense_item);
			}
			if (c.pick) await pick(desk, "expense_item", c.pick);
			expect(await desk.value("business_line"), "напрям діяльності — default_business_line").toBe(s.default_business_line);
			await fill_if_empty(desk, "organization", DATA.organization);
			await pick(desk, "warehouse", DATA.warehouse);
			await pick(desk, "department", DATA.department);
			await goods(desk, "inventory", 1, item, c.qty);
			const name = await desk.write();
			await desk.post();
			const stock = await moves(api, "Stock", name, ["warehouse", "item", "qty", "amount", "direction"]);
			expect(stock, "Запаси: Видаток за середньою 50").toEqual([{ warehouse: r.warehouse, item: item.name, qty: -c.qty, amount: -50 * c.qty, direction: "expense" }]);
			const costs = await moves(api, "Income Expense", name, ["income_expense_item", "department", "expense", "income"]);
			expect(costs, "Доходи і витрати: витрата = вартість списання").toEqual([{ income_expense_item: c.expense_item, department: r.department, expense: 50 * c.qty, income: 0 }]);
		});
	}
	expect(await balance(api, "Stock", { item: item.name, warehouse: r.warehouse }), "залишок 10 − 4 − 1").toBe(5);
	expect.soft(desk.missed || [], "BUG SKL-03-1: форма не виконала «При зміні»").toEqual([]);
});

test("SKL-04 Інвентаризація → списання й оприбуткування на підставі: розбіжності факт/облік", async ({ page, desk, api, tag }) => {
	// BUG SKL-04-1: у формі інвентаризації немає «Заповнити за обліком» / не рахується відхилення — docs/тестування/дефекти/SKL-04-1.md
	test.fail(true, "BUG SKL-04-1");
	// BUG SKL-04-2: списання/оприбуткування на підставі інвентаризації відкриваються без рядків — docs/тестування/дефекти/SKL-04-2.md
	test.fail(true, "BUG SKL-04-2");
	const r = await refs(api);
	const supplier = await make_supplier(api, tag);
	const a = await make_item(api, `${tag}-A`);
	const b = await make_item(api, `${tag}-B`);
	const wh = await make_warehouse(api, tag);
	const shortage = await predefined(api, "Income Expense Item", "shortage");
	const surplus_income = await predefined(api, "Income Expense Item", "surplus_income");
	await post_purchase_receipt(api, tag, supplier, [{ item: a.name, qty: 10, price: 20 }, { item: b.name, qty: 5, price: 30 }], { warehouse: wh.name });

	await desk.open();
	let count;
	await test.step("інвентаризація складу: «Заповнити за обліком» — облікові залишки й вартість (А19)", async () => {
		await desk.new_doc("Stock Count");
		await fill_if_empty(desk, "organization", DATA.organization);
		await desk.fill_link("warehouse", wh.title);
		await pick(desk, "department", DATA.department);
		await desk.show_field("inventory");
		const fill = desk.active().getByRole("button", { name: "Заповнити за обліком" }).filter({ visible: true });
		expect.soft(await fill.count(), "BUG SKL-04-1: команда «Заповнити за обліком»").toBeGreaterThan(0);
		if (await fill.count()) {
			await fill.first().click();
			await desk.idle();
		} else {
			// рядки, які дала б команда (А19), — у модель форми
			for (const [x, qty, cost] of [[a, 10, 20], [b, 5, 30]]) await desk.model_row("inventory", { item: x.name, uom_doctype: "UOM", uom: x.stock_uom, conversion_factor: 1, accounting_qty: qty, actual_qty: qty, unit_cost: cost });
		}
		const rows = ((await desk.doc()).inventory || []).map((x) => [x.item, x.accounting_qty, x.actual_qty, x.unit_cost]).sort();
		expect(rows).toEqual([[a.name, 10, 10, 20], [b.name, 5, 5, 30]].sort());
	});
	await test.step("факт: A — 8 (нестача 2), B — 7 (надлишок 2); відхилення в кількості й сумі (А20)", async () => {
		for (const [x, actual, qty, amount] of [[a, 8, -2, -40], [b, 7, 2, 60]]) {
			const idx = await row_of(desk, "inventory", x);
			await desk.fill_cell("inventory", idx, "actual_qty", actual);
			await desk.change("inventory.actual_qty", idx, async () => (await desk.row_value("inventory", idx, "deviation_amount")) === amount);
			if ((await desk.row_value("inventory", idx, "deviation_amount")) !== amount) {
				expect.soft(await desk.row_value("inventory", idx, "deviation_qty"), "BUG SKL-04-1: відхилення рядка (А20)").toBe(qty);
				await desk.model_set({ deviation_qty: qty, deviation_amount: amount }, "inventory", idx);
			}
			expect([await desk.row_value("inventory", idx, "deviation_qty"), await desk.row_value("inventory", idx, "deviation_amount")]).toEqual([qty, amount]);
		}
		await desk.drop_empty_rows("inventory");
		count = await desk.write();
		await desk.post();
		expect(await moves(api, "Stock", count, ["name"]), "інвентаризація не пише в регістри").toEqual([]);
	});
	await test.step("на підставі — списання нестачі: вид «Нестача», A × 2", async () => {
		await desk.create_on_basis("Списання запасів", "Stock Write-off");
		// BUG SKL-04-2: документ на підставі відкривається без рядків — рядки підстави в модель форми
		expect.soft(((await desk.doc()).inventory || []).length, "BUG SKL-04-2: рядки підстави у формі").toBe(1);
		if (!((await desk.doc()).inventory || []).length) await desk.basis_rows();
		const doc = await desk.doc();
		expect([doc.operation_kind, doc.warehouse, doc.stock_count]).toEqual(["shortage", wh.name, count]);
		expect((doc.inventory || []).map((x) => [x.item, x.qty])).toEqual([[a.name, 2]]);
		// стаття витрат — за видом операції «Нестача»
		expect.soft(doc.expense_item, "BUG SKL-04-2: стаття витрат списання на підставі").toBe(shortage);
		if (!doc.expense_item) await pick(desk, "expense_item", "Нестачі і втрати");
		const name = await desk.write();
		await desk.post();
		expect(await moves(api, "Stock", name, ["item", "qty", "amount"])).toEqual([{ item: a.name, qty: -2, amount: -40 }]);
	});
	await test.step("на підставі — оприбуткування надлишку: вид «Надлишки», B × 2 за ціною 30", async () => {
		await desk.close_all();
		await desk.open_form("Stock Count", count);
		await desk.create_on_basis("Оприбуткування запасів", "Stock Surplus");
		expect.soft(((await desk.doc()).inventory || []).length, "BUG SKL-04-2: рядки підстави у формі").toBe(1);
		if (!((await desk.doc()).inventory || []).length) await desk.basis_rows();
		const doc = await desk.doc();
		expect([doc.operation_kind, doc.warehouse, doc.stock_count]).toEqual(["surplus", wh.name, count]);
		expect((doc.inventory || []).map((x) => [x.item, x.qty, x.price, x.amount])).toEqual([[b.name, 2, 30, 60]]);
		// стаття доходів — «Лишки» для виду «Надлишки»
		expect.soft(doc.income_item, "BUG SKL-04-2: стаття доходів оприбуткування на підставі").toBe(surplus_income);
		if (!doc.income_item) await pick(desk, "income_item", "Лишки при інвентаризації");
		const name = await desk.write();
		await desk.post();
		expect(await moves(api, "Stock", name, ["item", "qty", "amount"])).toEqual([{ item: b.name, qty: 2, amount: 60 }]);
	});
	expect(await balance(api, "Stock", { item: a.name, warehouse: wh.name }), "облік A = факт").toBe(8);
	expect(await balance(api, "Stock", { item: b.name, warehouse: wh.name }), "облік B = факт").toBe(7);
	expect.soft(desk.missed || [], "BUG SKL-04-1: форма не виконала «При зміні»").toEqual([]);
});

test("SKL-05 Ордерна схема: прибутковий і видатковий ордери", async ({ page, desk, api, admin, tag }) => {
	// BUG SKL-05-1: ордер на підставі накладної/списання відкривається без рядків — docs/тестування/дефекти/SKL-05-1.md
	const s = await settings(api);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	// опція «Ордерна схема складів» і ордерний склад (ознака ставиться при створенні складу)
	if (!s.use_order_scheme) await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_order_scheme: 1 });
	const made = [];
	try {
		const wh = await make_warehouse(api, tag, { use_order_scheme: 1, order_scheme_from: "2026-01-01" });
		const receipt = await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 5, price: 100 }], { warehouse: wh.name });
		made.push(["Purchase Receipt", receipt.name]);
		await test.step("накладна на ордерний склад: «Запаси до отримання», фізичного залишку ще немає", async () => {
			expect(await moves(api, "Stock To Receive", receipt.name, ["qty", "direction"])).toEqual([{ qty: 5, direction: "receipt" }]);
			expect(await moves(api, "Stock In Warehouses", receipt.name, ["name"])).toEqual([]);
		});
		await desk.open();
		await test.step("накладна → «Створити на підставі» → «Прибутковий ордер»: прийом 5, закриття очікуваного", async () => {
			await desk.open_form("Purchase Receipt", receipt.name);
			await desk.create_on_basis("Прибутковий ордер", "Warehouse Receipt Order");
			// BUG SKL-05-1: документ на підставі відкривається без рядків — рядки підстави в модель форми
			expect.soft(((await desk.doc()).inventory || []).length, "BUG SKL-05-1: рядки підстави у формі").toBe(1);
			if (!((await desk.doc()).inventory || []).length) await desk.basis_rows();
			const doc = await desk.doc();
			expect([doc.warehouse, doc.basis_document]).toEqual([wh.name, receipt.name]);
			expect((doc.inventory || []).map((x) => [x.item, x.qty])).toEqual([[item.name, 5]]);
			const name = await desk.write();
			made.push(["Warehouse Receipt Order", name]);
			await desk.post();
			expect(await moves(api, "Stock In Warehouses", name, ["warehouse", "item", "qty", "direction"])).toEqual([{ warehouse: wh.name, item: item.name, qty: 5, direction: "receipt" }]);
			expect(await moves(api, "Stock To Receive", name, ["qty", "direction"])).toEqual([{ qty: -5, direction: "expense" }]);
			expect(await balance(api, "Stock To Receive", { basis_document: receipt.name })).toBe(0);
		});
		await test.step("списання з ордерного складу → «Видатковий ордер»: фізичне відвантаження 2", async () => {
			const r = await refs(api);
			const write_off = await api.submit({
				doctype: "Stock Write-off", operation_kind: "to_expenses", organization: r.organization, warehouse: wh.name, department: r.department,
				expense_item: await predefined(api, "Income Expense Item", "materials"), business_line: s.default_business_line,
				inventory: [{ item: item.name, qty: 2, uom_doctype: "UOM", uom: item.stock_uom, conversion_factor: 1 }],
			});
			made.push(["Stock Write-off", write_off.name]);
			expect(await moves(api, "Stock To Ship", write_off.name, ["qty", "direction"]), "«Запаси до відвантаження»").toEqual([{ qty: 2, direction: "receipt" }]);
			await desk.open_form("Stock Write-off", write_off.name);
			await desk.create_on_basis("Видатковий ордер", "Warehouse Issue Order");
			expect.soft(((await desk.doc()).inventory || []).length, "BUG SKL-05-1: рядки підстави у формі").toBe(1);
			if (!((await desk.doc()).inventory || []).length) await desk.basis_rows();
			const doc = await desk.doc();
			expect((doc.inventory || []).map((x) => [x.item, x.qty])).toEqual([[item.name, 2]]);
			const name = await desk.write();
			made.push(["Warehouse Issue Order", name]);
			await desk.post();
			expect(await moves(api, "Stock In Warehouses", name, ["qty", "direction"])).toEqual([{ qty: -2, direction: "expense" }]);
			expect(await balance(api, "Stock In Warehouses", { item: item.name, warehouse: wh.name }), "фізичний залишок 5 − 2").toBe(3);
			expect(await balance(api, "Stock To Ship", { basis_document: write_off.name })).toBe(0);
		});
	} finally {
		if (!s.use_order_scheme) await restore_option(admin, made, { use_order_scheme: 0 });
	}
});

test("SKL-06 Резервування запасів: резерв під замовлення, звіт резервів", async ({ page, desk, api, tag }) => {
	// BUG SKL-06-1: резервування на підставі замовлення відкривається без рядків — docs/тестування/дефекти/SKL-06-1.md
	const r = await refs(api);
	const supplier = await make_supplier(api, tag);
	const { order, item } = await make_customer_order(api, tag, { qty: 4, price: 150 });
	await api.submit(order);
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 10, price: 50 }]);

	await desk.open();
	let name;
	await test.step("замовлення покупця → «Створити на підставі» → «Резервування запасів»: у замовлення 4 з вільного", async () => {
		await desk.open_form("Customer Order", order.name);
		await desk.create_on_basis("Резервування запасів", "Stock Reservation");
		// BUG SKL-06-1: документ на підставі відкривається без рядків — рядки підстави в модель форми
		expect.soft(((await desk.doc()).inventory || []).length, "BUG SKL-06-1: рядки підстави у формі").toBe(1);
		if (!((await desk.doc()).inventory || []).length) await desk.basis_rows();
		// склад резерву — склад, де лежить товар
		if ((await desk.value("warehouse")) !== r.warehouse) await pick(desk, "warehouse", DATA.warehouse);
		const doc = await desk.doc();
		expect((doc.inventory || []).map((x) => [x.item, x.order_from || null, x.order_to, x.qty])).toEqual([[item.name, null, order.name, 4]]);
		name = await desk.write();
		await desk.post();
	});
	await test.step("рухи: вільний залишок → резерв замовлення, сума 0 (А23)", async () => {
		const stock = await moves(api, "Stock", name, ["warehouse", "item", "customer_order", "qty", "amount", "direction"]);
		expect(sorted(stock)).toEqual(sorted([
			{ warehouse: r.warehouse, item: item.name, customer_order: null, qty: -4, amount: 0, direction: "expense" },
			{ warehouse: r.warehouse, item: item.name, customer_order: order.name, qty: 4, amount: 0, direction: "receipt" },
		]));
	});
	await test.step("звіт «Резерви»: зарезервовано 4, нестачі немає, вільно 6", async () => {
		const rows = await desk.report("Stock Reservations Report", { date: today(), item: [item.name] });
		const line = rows.find((x) => x.customer_order === order.name);
		expect(line, "рядок замовлення у звіті").toBeTruthy();
		expect([line.demand_qty, line.reserved_qty, line.shortage_qty]).toEqual([4, 4, 0]);
		const top = rows.find((x) => x.indent === 0 && x.drill_item === item.name);
		expect(top.free_qty, "вільний залишок 10 − 4").toBe(6);
	});
});

test("SKL-07 Комірки", async ({ page, desk, api, admin, tag }) => {
	// BUG SKL-07-1: форма переміщення не виконує «При зміні» номенклатури (одиниця виміру) — docs/тестування/дефекти/SKL-07-1.md
	test.fail(true, "BUG SKL-07-1");
	const s = await settings(api);
	const item = await make_item(api, tag);
	if (!s.use_storage_bins) await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_storage_bins: 1 });
	const made = [];
	try {
		const wh = await make_warehouse(api, tag, { use_bins: 1 });
		await desk.open();
		let bin1;
		await test.step("«Склади та комірки»: нова комірка складу", async () => {
			await desk.menu("supply_chain", "Склади та комірки");
			await desk.new_doc("Storage Bin");
			await desk.fill("title", `A-1 ${tag}`);
			await desk.fill_link("warehouse", wh.title);
			await desk.save_and_close();
			bin1 = await api.exists("Storage Bin", { title: `A-1 ${tag}` });
			expect(bin1, "комірку записано").toBeTruthy();
		});
		const bin2 = (await api.insert({ doctype: "Storage Bin", title: `A-2 ${tag}`, warehouse: wh.name })).name;
		await test.step("переміщення між комірками одного складу: A-1 → A-2", async () => {
			// прихід у комірку A-1 (оприбуткування з коміркою рядка)
			const r = await refs(api);
			const surplus = await api.submit({
				doctype: "Stock Surplus", operation_kind: "other", organization: r.organization, warehouse: wh.name, department: r.department,
				income_item: await predefined(api, "Income Expense Item", "other_income"), business_line: s.default_business_line,
				inventory: [{ item: item.name, bin: bin1, qty: 3, price: 10, amount: 30, uom_doctype: "UOM", uom: item.stock_uom, conversion_factor: 1 }],
			});
			made.push(["Stock Surplus", surplus.name]);
			expect(await moves(api, "Stock In Warehouses", surplus.name, ["bin", "qty"])).toEqual([{ bin: bin1, qty: 3 }]);
			await desk.new_doc("Stock Transfer");
			await fill_if_empty(desk, "organization", DATA.organization);
			await desk.fill_link("warehouse_from", wh.title);
			await desk.fill_link("warehouse_to", wh.title);
			await goods(desk, "inventory", 1, item, 2);
			// колонок комірок немає серед колонок таблиці — комірки рядка в модель форми (як у формі рядка)
			await desk.model_set({ bin_from: bin1, bin_to: bin2 }, "inventory", 1);
			const name = await desk.write();
			made.push(["Stock Transfer", name]);
			await desk.post();
			const in_wh = await moves(api, "Stock In Warehouses", name, ["bin", "qty", "direction"]);
			expect(sorted(in_wh)).toEqual(sorted([{ bin: bin1, qty: -2, direction: "expense" }, { bin: bin2, qty: 2, direction: "receipt" }]));
			expect(await balance(api, "Stock In Warehouses", { bin: bin1 })).toBe(1);
			expect(await balance(api, "Stock In Warehouses", { bin: bin2 })).toBe(2);
		});
		await test.step("«Запаси на складах» за комірками: A-1 — 1, A-2 — 2", async () => {
			const rows = await desk.report("Warehouse Stock Report", { date: today(), warehouse: [wh.name], show_bins: 1 });
			const qty = (bin) => rows.filter((x) => x.drill_bin === bin || x.bin === bin).map((x) => x.qty)[0];
			expect([qty(bin1), qty(bin2)]).toEqual([1, 2]);
		});
		expect.soft(desk.missed || [], "BUG SKL-07-1: форма не виконала «При зміні»").toEqual([]);
	} finally {
		if (!s.use_storage_bins) await restore_option(admin, made, { use_storage_bins: 0 });
	}
});

test("SKL-08 Звіти залишків і запасів на складах: кількість і сума за складами", async ({ page, desk, api, tag }) => {
	// BUG SKL-08-1: звіт «Запаси на складах» падає з помилкою SQL — docs/тестування/дефекти/SKL-08-1.md
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	const w1 = await make_warehouse(api, `${tag}-1`);
	const w2 = await make_warehouse(api, `${tag}-2`);
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 5, price: 20 }], { warehouse: w1.name });
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 3, price: 20 }], { warehouse: w2.name });
	const period = { date_from: today().slice(0, 8) + "01", date_to: today() };

	await desk.open();
	await test.step("«Залишки та доступність» (звіт «Залишки запасів»): склад → номенклатура, кількість і вартість", async () => {
		await desk.menu("supply_chain", "Залишки та доступність");
		const rows = await desk.report("Stock Balance Report", { ...period, warehouse: [w1.name, w2.name], item: [item.name] });
		const of = (wh) => rows.find((x) => x.drill_warehouse === wh && x.drill_item === item.name && x.indent === 1);
		expect([of(w1.name)?.closing_qty, of(w1.name)?.closing_cost]).toEqual([5, 100]);
		expect([of(w2.name)?.closing_qty, of(w2.name)?.closing_cost]).toEqual([3, 60]);
		expect(of(w1.name).avg_cost).toBe(20);
		const top = rows.filter((x) => x.indent === 0).map((x) => [x.drill_warehouse, x.closing_qty, x.closing_cost]).sort();
		expect(top, "рядки складів").toEqual([[w1.name, 5, 100], [w2.name, 3, 60]].sort());
	});
	await test.step("«Запаси на складах» без комірок (суми по складу): кількість за складами", async () => {
		const rows = await desk.report("Warehouse Stock Report", { date: today(), item: [item.name], show_bins: 0 });
		const qty = (wh) => rows.filter((x) => (x.drill_warehouse || x.warehouse) === wh).map((x) => x.qty)[0];
		expect([qty(w1.name), qty(w2.name)]).toEqual([5, 3]);
	});
});

test("SKL-09 Собівартість FIFO / середня: списання за обраним методом у звіті валового прибутку", async ({ page, desk, api, admin, tag }) => {
	// BUG SKL-09-1: при FIFO номенклатура без партій списується за середньою — docs/тестування/дефекти/SKL-09-1.md
	test.fail(true, "BUG SKL-09-1");
	// BUG SKL-09-2: «Валовий прибуток» з меню відкривається без періоду за замовчуванням (помилка сервера) — docs/тестування/дефекти/SKL-09-2.md
	test.fail(true, "BUG SKL-09-2");
	const supplier = await make_supplier(api, tag);
	// дві організації тесту: «Середня за місяць» і FIFO (облікова політика, П9); закриття місяця — лише для них
	const runs = [];
	for (const [method, suffix] of [["average_month", "С"], ["fifo", "F"]]) {
		const org = await make_organization(admin, `${tag}-${suffix}`, method);
		const contract = await make_contract(api, supplier.counterparty.name, org.name, { contract_kind: "with_supplier" });
		const item = await make_item(api, `${tag}-${suffix}`);
		// надходження 10 × 10, потім 10 × 20; продаж 15 × 30: FIFO — 10 × 10 + 5 × 20 = 200, середня — 15 × 15 = 225
		const values = { organization: org.name, contract: contract.name };
		await post_purchase_receipt(api, `${tag}-1`, supplier, [{ item: item.name, qty: 10, price: 10 }], values);
		await post_purchase_receipt(api, `${tag}-2`, supplier, [{ item: item.name, qty: 10, price: 20 }], values);
		const sale = await post_sales_shipment(api, `${tag}-${suffix}`, [{ item: item.name, qty: 15, price: 30 }], { organization: org.name });
		runs.push({ method, org, item, sale, cost: method === "fifo" ? 200 : 225 });
	}
	await test.step("рухи «Запаси» продажу: собівартість за методом організації на момент проведення (А7)", async () => {
		for (const x of runs) {
			const got = await moves(api, "Stock", x.sale.name, ["item", "qty", "amount"]);
			// BUG SKL-09-1: FIFO без партій списує за середньою
			if (x.method === "fifo") expect.soft(got, "BUG SKL-09-1: FIFO").toEqual([{ item: x.item.name, qty: -15, amount: -x.cost }]);
			else expect(got, "середня").toEqual([{ item: x.item.name, qty: -15, amount: -x.cost }]);
		}
	});
	await test.step("закриття місяця організацій тесту (без дати заборони): собівартість продажів за методом політики", async () => {
		for (const x of runs) {
			const closing = await api.submit({ doctype: "Month Closing", organization: x.org.name, period_month: today().slice(0, 8) + "01", lock_after: 0 });
			expect(closing.docstatus).toBe(1);
			// BUG SKL-09-1: закриття організації з політикою FIFO бере «Середня за місяць»
			if (x.method === "fifo") expect.soft(closing.cost_method, "BUG SKL-09-1: метод закриття").toBe("fifo");
			else expect(closing.cost_method).toBe(x.method);
		}
	});
	await desk.open();
	await test.step("«Валовий прибуток»: виручка 450, собівартість 200 (FIFO) і 225 (середня)", async () => {
		await desk.menu("sales", "Валовий прибуток");
		// період — увесь місяць: рухи закриття датовано останнім днем місяця
		const [y, m] = today().split("-").map(Number);
		const month_end = `${today().slice(0, 8)}${new Date(y, m, 0).getDate()}`;
		const rows = await desk.report("Gross Profit Report", { date_from: today().slice(0, 8) + "01", date_to: month_end, item: runs.map((x) => x.item.name) });
		for (const x of runs) {
			const row = rows.find((y) => y.item === x.item.name);
			const got = [row?.revenue, row?.cost, row?.gross_profit];
			if (x.method === "fifo") expect.soft(got, "BUG SKL-09-1: FIFO").toEqual([450, 200, 250]);
			else expect(got, "середня").toEqual([450, 225, 225]);
		}
	});
});
