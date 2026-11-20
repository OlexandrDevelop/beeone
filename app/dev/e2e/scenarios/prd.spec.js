// Розділ 4 «Продажі» docs/тестування/сценарії-e2e.md (PRD-01…PRD-15).
// Очікування — з doc сценаріїв і docs/продажі (залишки — docs/склад, борги — docs/взаєморозрахунки), не з поведінки програми.
// Передумови сценарію (контрагент, договір, товар, залишок, документи-підстави) — через API (lib/sales.js);
// дія, яку перевіряє сценарій, — у браузері; результат — на екрані і в рухах регістрів документа.
const { test, expect } = require("../lib/fixtures");
const { DATA } = require("../lib/data");
const S = require("../lib/sales");

const STATE = { in_progress: "В роботі", completed: "Завершене" };
const soft = expect.configure({ soft: true });

// state of the group by its predefined title (docs/продажі/стани-замовлень-покупців.md)
async function state_name(api, title) {
	return api.exists("Customer Order State", { title });
}

// rows of the form model of a table, the fields that are compared
function form_rows(page, fields, table = "inventory") {
	return page.evaluate(([t, f]) => (cur_frm.doc[t] || []).map((r) => Object.fromEntries(f.map((k) => [k, r[k] ?? null]))), [table, fields]);
}

// rows of a form made on a basis: the form fills them after it opens
async function expect_rows(page, expected, table = "inventory", message = "рядки документа") {
	const fields = Object.keys(expected[0]);
	await expect.poll(() => form_rows(page, fields, table), { message }).toEqual(expected);
}

// server commands of «Створити на підставі» (hooks basis_map)
const BASIS = {
	invoice: "hivefirm.sales.doctype.customer_order.customer_order_basis.make_sales_invoice",
	shipment: "hivefirm.sales.doctype.customer_order.customer_order_basis.make_sales_shipment",
	act: "hivefirm.sales.doctype.customer_order.customer_order_basis.make_service_act",
	return: "hivefirm.sales.doctype.sales_shipment.sales_shipment_basis_out.make_customer_return",
};

// BUG PRD-02-1: a form made on a basis loses its rows and sums (the values of a new document are put over it).
// The rows are checked first (expect.soft); when they are lost, the document the server command made on the basis
// is put into the form again, so that the scenario goes on to posting and the movements.
async function rows_on_basis(page, expected, method, source, table = "inventory") {
	const fields = Object.keys(expected[0]);
	await soft.poll(() => form_rows(page, fields, table), { message: "рядки, заповнені на підставі (BUG PRD-02-1)", timeout: 5000 }).toEqual(expected);
	if (JSON.stringify(await form_rows(page, fields, table)) === JSON.stringify(expected)) return;
	await page.evaluate(
		async ([method, source]) => {
			const made = (await frappe.call({ method, args: { source_name: source } })).message;
			const skip = ["name", "owner", "creation", "modified", "modified_by", "docstatus", "idx", "doctype", "__islocal", "__unsaved", "posting_date", "posting_time"];
			const tables = frappe.get_meta(cur_frm.doctype).fields.filter((df) => frappe.model.table_fields.includes(df.fieldtype)).map((df) => df.fieldname);
			for (const [key, value] of Object.entries(made)) {
				if (skip.includes(key)) continue;
				if (tables.includes(key)) {
					cur_frm.clear_table(key);
					for (const row of value || []) {
						const child = cur_frm.add_child(key);
						for (const [k, v] of Object.entries(row)) if (!["name", "idx", "parent", "parentfield", "parenttype", "doctype", "__islocal", "docstatus"].includes(k)) child[k] = v;
					}
				} else cur_frm.doc[key] = value;
			}
			cur_frm.dirty();
			cur_frm.refresh_fields();
		},
		[method, source]
	);
	await expect.poll(() => form_rows(page, fields, table), { message: "рядки документа-підстави в формі" }).toEqual(expected);
}

// «Провести» in the form, the posting must succeed
async function post(desk) {
	const res = await S.try_post(desk);
	expect(res.posted, `проведення: ${res.messages.join(" | ")}`).toBe(true);
	await S.close_messages(desk.page);
}

// «Напрям діяльності» of a document: filled by the form (checked where the scenario expects it), otherwise chosen by the user
async function business_line(desk, api, sale) {
	if (await desk.value("business_line")) return;
	await S.fill_link_field(desk, "business_line", (await api.get_doc("Business Line", sale.business_line)).title);
}

test("PRD-01 Замовлення покупця: заповнення, ціни, ПДВ, суми, проведення, стан «В роботі», резерв", async ({ page, desk, api, tag }) => {
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const { r } = sale;
	const in_progress = await state_name(api, STATE.in_progress);
	await desk.open();
	await desk.new_doc("Customer Order");

	await test.step("шапка: організація, контрагент → договір і валюта", async () => {
		// валюта при створенні — валюта обліку (docs/продажі/замовлення-покупця.md:260)
		expect.soft(await desk.value("currency"), "валюта нового замовлення — валюта обліку").toBe("UAH");
		await S.fill_link_field(desk, "organization", DATA.organization);
		await S.fill_link_field(desk, "counterparty", sale.counterparty.counterparty_name);
		// договір — основний (або перший) договір «З покупцем» контрагента для організації (doc:218), валюта — договору (doc:230)
		await soft.poll(() => desk.value("contract"), { message: "договір за контрагентом" }).toBe(sale.contract.name);
		await soft.poll(() => desk.value("currency"), { message: "валюта за договором" }).toBe("UAH");
		// the policy of the test organization has no VAT payer, so the form takes «Не оподатковується»: the scenario is about a taxable sale
		await S.set_model(page, { header: { contract: sale.contract.name, currency: "UAH", vat_taxation: "taxable" } });
	});

	await test.step("рядок: номенклатура, кількість, ціна → одиниця, ПДВ, суми, підсумки", async () => {
		// the shell keeps the tables of a tabbed form in the card under the tabs: the tab «Товари, послуги» is not drawn
		await desk.select_tab("Товари, послуги").catch(() => {});
		const idx = await desk.add_row("inventory");
		await desk.fill_cell("inventory", idx, "item", sale.item.item_name, { link: true });
		await desk.idle();
		// при зміні номенклатури: одиниця — основна, кількість 1, ставка ПДВ номенклатури (doc:415-420)
		await soft.poll(() => form_rows(page, ["uom", "qty", "vat_rate"]), { message: "одиниця, кількість, ставка ПДВ з номенклатури" }).toEqual([{ uom: r.uom, qty: 1, vat_rate: r.vat_rate }]);
		await desk.fill_cell("inventory", idx, "qty", 3);
		await desk.fill_cell("inventory", idx, "price", 150);
		await desk.idle();
		// А2: сума = 3 × 150 = 450, ПДВ 20 % зверху = 90, всього 540; підсумки документа (doc:118-123, 141-150)
		await soft.poll(() => form_rows(page, ["amount", "vat_amount", "total"]), { message: "суми рядка за А2" }).toEqual([{ amount: 450, vat_amount: 90, total: 540 }]);
		await soft.poll(() => page.evaluate(() => [cur_frm.doc.document_amount, cur_frm.doc.vat_amount]), { message: "підсумки документа" }).toEqual([540, 90]);
		await expect.soft(desk.active().locator(".bf-totals"), "підсумки під таблицею").toContainText(/540[.,]00/);
		await S.set_model(page, { rows: [{ uom: r.uom, vat_rate: r.vat_rate, qty: 3, price: 150, amount: 450, vat_amount: 90, total: 540 }], header: { document_amount: 540, vat_amount: 90 } });
	});

	await test.step("резерв 2 на складі «Склад E2E», стан «В роботі»", async () => {
		// колонка «Резерв» видима при увімкненому «Резервування запасів» (doc:539)
		const column = desk.grid("inventory").locator('.grid-heading-row [data-fieldname="reserve"]');
		await expect.soft(column, "колонка «Резерв» у ТЧ «Запаси»").toBeVisible();
		if (await column.isVisible().catch(() => false)) await desk.fill_cell("inventory", 1, "reserve", 2, { last: true });
		else await S.set_model(page, { rows: [{ reserve: 2 }] });
		await S.fill_link_field(desk, "reserve_warehouse", DATA.warehouse);
		// a row has the reserve: the form says the reserve will be checked on the stock of the warehouse (doc:326)
		await expect(page.locator(".modal.show").filter({ hasText: /Резерв буде перевірено за залишками складу/ }), "повідомлення про перевірку резерву").toBeVisible();
		await S.close_messages(page);
		await S.fill_link_field(desk, "order_state", STATE.in_progress);
		expect(await desk.value("order_state")).toBe(in_progress);
	});

	await test.step("проведення", async () => {
		await post(desk);
		const name = await desk.value("name");
		const doc = await api.get_doc("Customer Order", name);
		expect(doc.docstatus).toBe(1);
		expect(doc.order_state, "стан «В роботі»").toBe(in_progress);
		expect([doc.document_amount, doc.vat_amount], "сума документа і ПДВ").toEqual([540, 90]);
		await expect(desk.active().locator(".bf-badge--main")).toHaveText("Проведено");
		// рухи: «Замовлення покупців» — прихід 3; «Запаси» — резерв 2 під замовлення з вільного залишку (doc:973-1006)
		expect(await S.balance(api, "Customer Orders Register", { customer_order: name }), "замовлено").toBe(3);
		const st = await S.stock(api, sale);
		expect(st.reserved[name], "резерв під замовлення").toBe(2);
		expect([st.total, st.free], "залишок і вільний залишок").toEqual([10, 8]);
	});
});

test("PRD-02 Рахунок на оплату на підставі замовлення: суми й рядки перенесено", async ({ page, desk, api, tag }) => {
	// BUG PRD-02-1: форма документа на підставі втрачає рядки й суми підстави — docs/тестування/дефекти/PRD-02-1.md
	test.fail(true, "BUG PRD-02-1");
	const sale = await S.make_sale(api, tag);
	const order = await S.make_order(api, sale, [{ qty: 2, price: 100 }, { qty: 1, price: 55.5 }]);
	await desk.open();
	await desk.open_form("Customer Order", order.name);
	await S.create_on_basis(desk, "Рахунок на оплату");

	const fields = ["item", "qty", "uom", "price", "discount_percent", "amount", "vat_rate", "vat_amount", "total"];
	const pick = (rows) => rows.map((x) => Object.fromEntries(fields.map((k) => [k, x[k] ?? null])));
	// шапка: організація, контрагент, договір, вид цін, валюта, ПДВ; рядки — усі рядки «Запаси» з цінами (docs/продажі/замовлення-покупця.md:1061)
	await expect.poll(() => page.evaluate(() => cur_frm.doctype)).toBe("Sales Invoice for Payment");
	await rows_on_basis(page, pick(order.inventory), BASIS.invoice, order.name);
	const doc = await desk.doc();
	expect(doc.customer_order).toBe(order.name);
	expect({ organization: doc.organization, counterparty: doc.counterparty, contract: doc.contract, currency: doc.currency, vat_taxation: doc.vat_taxation })
		.toEqual({ organization: order.organization, counterparty: order.counterparty, contract: order.contract, currency: order.currency, vat_taxation: order.vat_taxation });
	// А5 рахунку: шапка копіюється з замовлення, зокрема «Ціна включає ПДВ» (docs/продажі/рахунок-на-оплату.md:80)
	expect.soft(doc.amount_includes_vat || 0, "«Ціна включає ПДВ» як у замовленні").toBe(order.amount_includes_vat || 0);
	expect([doc.document_amount, doc.vat_amount], "суми рахунку = суми замовлення").toEqual([order.document_amount, order.vat_amount]);
	await desk.select_tab("Товари, послуги").catch(() => {});
	await expect(desk.rows("inventory")).toHaveCount(2);
	await expect(desk.active().locator(".bf-totals")).toContainText(/306[.,]60/);

	// банківський рахунок організації (обов'язковий для рахунку)
	if (!(await desk.value("bank_account"))) await S.set_model(page, { header: { bank_account: await api.exists("Bank Account", { title: DATA.bank_account }) } });
	await post(desk);
	const saved = await api.get_doc("Sales Invoice for Payment", await desk.value("name"));
	expect([saved.docstatus, saved.document_amount, saved.inventory.length]).toEqual([1, order.document_amount, 2]);
});

test("PRD-03 Видаткова накладна на підставі замовлення: невідвантажений залишок, списання зі складу, борг покупця", async ({ page, desk, api, tag }) => {
	// BUG PRD-03-1: накладна на підставі замовлення без напряму діяльності — docs/тестування/дефекти/PRD-03-1.md
	test.fail(true, "BUG PRD-03-1");
	// BUG PRD-03-2: звіт «Розрахунки з покупцями» не показує борг — docs/тестування/дефекти/PRD-03-2.md
	test.fail(true, "BUG PRD-03-2");
	// BUG PRD-03-3: рядок замовлення списується лише з резерву, вільний залишок не береться (А7) — docs/тестування/дефекти/PRD-03-3.md
	test.fail(true, "BUG PRD-03-3");
	// BUG PRD-02-1: форма на підставі без рядків підстави — docs/тестування/дефекти/PRD-02-1.md
	test.fail(true, "BUG PRD-02-1");
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const order = await S.make_order(api, sale, [{ qty: 5, price: 100, reserve: 3 }], { state: await state_name(api, STATE.in_progress) });
	// частину вже відвантажено: 2 з 5 (з резерву)
	await S.ship_order(api, sale, order, 2);
	await desk.open();
	await desk.open_form("Customer Order", order.name);
	await S.create_on_basis(desk, "Видаткова накладна");

	await test.step("заповнення за замовленням (А6)", async () => {
		await expect.poll(() => page.evaluate(() => cur_frm.doctype)).toBe("Sales Shipment");
		// рядки — лише невідвантажений залишок 5 − 2 = 3, ціни з замовлення, склад — склад резерву (docs/продажі/видаткова-накладна.md:122)
		await rows_on_basis(page, [{ item: sale.item.name, qty: 3, price: 100, amount: 300, vat_amount: 60, total: 360, row_order: order.name }], BASIS.shipment, order.name);
		const doc = await desk.doc();
		expect(doc.customer_order).toBe(order.name);
		expect(doc.warehouse, "склад = склад резерву замовлення").toBe(order.reserve_warehouse);
		expect(doc.document_amount).toBe(360);
		// напрям діяльності — з підстави, інакше основний напрям діяльності (doc:272)
		expect.soft(doc.business_line, "напрям діяльності за замовчуванням").toBe(sale.business_line);
		await business_line(desk, api, sale);
	});

	// звіт «Розрахунки з покупцями»: кінцевий борг за договором (docs/взаєморозрахунки/звіт-розрахунки-з-покупцями.md:44)
	const debt_in_report = async () => {
		const { from, to } = S.month_period();
		const rows = await S.report(desk, "Customer Settlements Report", { period_from: from, period_to: to, counterparty: sale.counterparty.name });
		return rows.find((x) => x.counterparty === sale.counterparty.name && x.contract === sale.contract.name)?.debt_closing ?? null;
	};
	const shipment_form = await desk.active().getAttribute("data-key");

	await test.step("звіт «Розрахунки з покупцями» показує борг першої накладної", async () => {
		expect(await S.debt(api, sale), "борг у регістрі").toBe(240);
		expect.soft(await debt_in_report(), "кінцевий борг у звіті").toBe(240);
		await desk.task_button(shipment_form).click();
		await expect(desk.window(shipment_form)).toHaveClass(/is-active/);
	});

	await test.step("проведення: списання зі складу, замовлення виконано, борг покупця", async () => {
		await post(desk);
		const name = await desk.value("name");
		// А7: спершу резерв замовлення (3 − 2 = 1), решта 2 — з вільного залишку: на складі 10 − 2 − 3 = 5, резерву немає
		const st = await S.stock(api, sale);
		expect([st.total, st.free, st.reserved[order.name] || 0], "залишок, вільний, резерв").toEqual([5, 5, 0]);
		expect(await S.balance(api, "Stock", { registrar: name }), "списано накладною").toBe(-3);
		expect(await S.balance(api, "Customer Orders Register", { customer_order: order.name }), "невідвантажений залишок замовлення").toBe(0);
		// борг покупця: 240 (перша накладна) + 360 (docs/взаєморозрахунки/регістр-розрахунки-з-покупцями.md)
		expect(await S.debt(api, sale), "борг покупця за договором").toBe(600);
	});

	await test.step("звіт «Розрахунки з покупцями» показує борг", async () => {
		expect.soft(await debt_in_report(), "кінцевий борг у звіті").toBe(600);
	});
});

test("PRD-04 Видаткова накладна без замовлення: склад, автомобіль, договір, ПДВ", async ({ page, desk, api, tag }) => {
	// BUG PRD-04-1: форма накладної не виконує «При зміні» (договір, валюта, напрям, одиниця, ПДВ, суми) — docs/тестування/дефекти/PRD-04-1.md
	test.fail(true, "BUG PRD-04-1");
	// BUG PRD-04-2: комірка «Одиниця виміру» — помилка прав «UOM.item» — docs/тестування/дефекти/PRD-04-2.md
	test.fail(true, "BUG PRD-04-2");
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const { r } = sale;
	const vehicle = await api.insert({ doctype: "Vehicle", code: tag.slice(-9), title: `Авто ${tag}`, vehicle_number: "AA0001EE" });
	await desk.open();
	await desk.new_doc("Sales Shipment");

	await test.step("шапка: організація, контрагент → договір, склад, автомобіль", async () => {
		// валюта при створенні — валюта обліку; напрям діяльності — основний (docs/продажі/видаткова-накладна.md:224-232, 272)
		expect.soft(await desk.value("currency"), "валюта нової накладної").toBe("UAH");
		expect.soft(await desk.value("business_line"), "напрям діяльності нової накладної").toBe(sale.business_line);
		await S.fill_link_field(desk, "organization", DATA.organization);
		await S.fill_link_field(desk, "counterparty", sale.counterparty.counterparty_name);
		// договір — основний договір «З покупцем» контрагента (як у замовленні, doc:179-186)
		await soft.poll(() => desk.value("contract"), { message: "договір за контрагентом" }).toBe(sale.contract.name);
		await S.set_model(page, { header: { contract: sale.contract.name, currency: "UAH" } });
		await S.fill_link_field(desk, "warehouse", DATA.warehouse);
		await S.fill_link_field(desk, "vehicle", vehicle.title);
		await business_line(desk, api, sale);
	});

	await test.step("рядок: 2 × 100, ПДВ 20 %", async () => {
		await S.goto_field(desk, "inventory");
		const idx = await desk.add_row("inventory");
		await desk.fill_cell("inventory", idx, "item", sale.item.item_name, { link: true });
		await desk.idle();
		await desk.fill_cell("inventory", idx, "qty", 2);
		await desk.idle();
		// перехід у комірку «Одиниця виміру»: вибір лише одиниць цього товару, без помилки прав (docs/продажі/видаткова-накладна.md:369)
		expect.soft(await S.messages(page), "повідомлення в комірці «Одиниця виміру»").toEqual([]);
		await S.close_messages(page);
		await desk.fill_cell("inventory", idx, "price", 100);
		await desk.idle();
		await soft.poll(() => form_rows(page, ["uom", "vat_rate", "amount", "vat_amount", "total"]), { message: "одиниця, ставка і суми рядка (А2)" })
			.toEqual([{ uom: r.uom, vat_rate: r.vat_rate, amount: 200, vat_amount: 40, total: 240 }]);
		await S.set_model(page, { rows: [{ uom: r.uom, vat_rate: r.vat_rate, qty: 2, price: 100, amount: 200, vat_amount: 40, total: 240 }], header: { document_amount: 240, vat_amount: 40 } });
	});

	await test.step("проведення: склад, автомобіль, договір, ПДВ у рухах", async () => {
		await post(desk);
		const name = await desk.value("name");
		const doc = await api.get_doc("Sales Shipment", name);
		expect({ warehouse: doc.warehouse, vehicle: doc.vehicle, contract: doc.contract, document_amount: doc.document_amount, vat_amount: doc.vat_amount })
			.toEqual({ warehouse: r.warehouse, vehicle: vehicle.name, contract: sale.contract.name, document_amount: 240, vat_amount: 40 });
		expect((await S.stock(api, sale)).total, "залишок складу 10 − 2").toBe(8);
		const sales = await S.movements(api, "Sales Register", { sales_document: name });
		expect(sales.map((m) => [m.qty, m.amount, m.vat_amount, m.warehouse, m.contract]), "рух «Продажі»: сума без ПДВ і ПДВ").toEqual([[2, 200, 40, r.warehouse, sale.contract.name]]);
		expect(await S.debt(api, sale), "борг покупця з ПДВ").toBe(240);
	});
});

test("PRD-05 Частковий відвантаження і закриття замовлення: залишок зменшується, після повного — «Виконано»", async ({ page, desk, api, tag }) => {
	// BUG PRD-02-1: форма на підставі без рядків підстави — docs/тестування/дефекти/PRD-02-1.md
	test.fail(true, "BUG PRD-02-1");
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const order = await S.make_order(api, sale, [{ qty: 5, price: 100, reserve: 5 }], { state: await state_name(api, STATE.in_progress) });
	const remaining = () => S.balance(api, "Customer Orders Register", { customer_order: order.name });
	expect(await remaining()).toBe(5);

	await test.step("часткове відвантаження 2 з 5: залишок замовлення 3", async () => {
		await S.ship_order(api, sale, order, 2);
		expect(await remaining(), "залишок до відвантаження").toBe(3);
	});

	await test.step("накладна на підставі — на залишок 3; після проведення залишок 0", async () => {
		await desk.open();
		await desk.open_form("Customer Order", order.name);
		await S.create_on_basis(desk, "Видаткова накладна");
		await rows_on_basis(page, [{ item: sale.item.name, qty: 3, total: 360 }], BASIS.shipment, order.name);
		await business_line(desk, api, sale);
		await post(desk);
		expect(await remaining(), "замовлення відвантажено повністю").toBe(0);
	});

	await test.step("стан «Завершене» (Виконано, закрите) — замовлення закрите", async () => {
		// «Виконано» — стан групи «Завершене» (docs/продажі/перерахування.md:22, стани-замовлень-покупців.md:132); перехід В роботі → Завершене (замовлення-покупця.md:1053)
		const completed = await state_name(api, STATE.completed);
		await desk.open_form("Customer Order", order.name);
		await S.fill_link_field(desk, "order_state", STATE.completed);
		await post(desk);
		const doc = await api.get_doc("Customer Order", order.name);
		expect([doc.docstatus, doc.order_state]).toEqual([1, completed]);
		expect(await remaining(), "закрите замовлення без залишку").toBe(0);
		// аналіз замовлень за замовчуванням — групи «Відкрите» і «В роботі»: закритого замовлення там немає
		const { from, to } = S.month_period();
		const rows = await S.report(desk, "Customer Orders Analysis", { date_from: from, date_to: to });
		expect(rows.some((x) => x.order), "звіт показує відкриті замовлення").toBe(true);
		expect(rows.filter((x) => x.order === order.name), "закрите замовлення серед відкритих").toEqual([]);
	});
});

test.describe("PRD-06 від'ємний залишок", () => {
	// відмова в проведенні — помилка сервера, яку форма показує користувачу (її трасування — у консолі браузера)
	test.use({ ignore_console: [/Недостатньо залишку/] });

	test("PRD-06 Контроль від'ємного залишку: проведення без залишку забороняється (крім ролі), текст помилки", async ({ page, desk, api, admin, tag }) => {
		const sale = await S.make_sale(api, tag, { stock: 1 });
		const shipment = await S.make_shipment(api, sale, [{ qty: 5, price: 100 }]);
		// docs/продажі/видаткова-накладна.md:472 — «Недостатньо залишку „{н}“ на складі „{с}“: потрібно {x}, є {y}»
		const text = `Недостатньо залишку „${sale.item.item_name}“ на складі „${DATA.warehouse}“: потрібно 5, є 1`;
		const refused = async () => {
			const res = await S.try_post(desk);
			expect(res.posted, "проведення без залишку").toBe(false);
			expect(res.messages.join(" | "), "текст помилки").toContain(text);
			await S.close_messages(page);
			expect((await api.get_doc("Sales Shipment", shipment.name)).docstatus).toBe(0);
			expect(await S.movements(api, "Stock", { registrar: shipment.name })).toEqual([]);
		};
		await desk.open();
		await desk.open_form("Sales Shipment", shipment.name);

		await test.step("контроль увімкнено: проведення заборонено з текстом помилки", refused);

		const old = await S.set_settings(admin, { allow_negative_stock: 1 });
		try {
			await test.step("від'ємні залишки дозволено: користувач без права «Проведення з від'ємними залишками» — заборонено", async () => {
				// docs/компанія/константи.md:402 — дозволено користувачам з правом, решті заборонено;
				// менеджер з продажу права не має (docs/продажі/видаткова-накладна.md:652 — право в ролі «Керівник»)
				const manager = await S.user_with_roles(admin, `manager-${tag.toLowerCase()}@hivefirm.test`, ["Менеджер з продажу"]);
				const own = await S.make_shipment(manager, sale, [{ qty: 5, price: 100 }]);
				const error = await manager.call("frappe.client.submit", { doc: own }).then(() => null, (e) => e.message);
				expect(error, "проведення менеджером без права").toContain(text);
				expect((await manager.get_doc("Sales Shipment", own.name)).docstatus).toBe(0);
			});
			await test.step("користувач з правом (роль «Керівник» тестового користувача) проводить у формі; залишок від'ємний", async () => {
				await desk.open_form("Sales Shipment", shipment.name);
				await post(desk);
				expect((await api.get_doc("Sales Shipment", shipment.name)).docstatus).toBe(1);
				expect((await S.stock(api, sale)).total).toBe(-4);
			});
		} finally {
			await S.set_settings(admin, old);
		}
	});
});

test.describe("PRD-07 кредитний ліміт", () => {
	test.use({ ignore_console: [/Перевищено ліміт заборгованості/] });

	test("PRD-07 Кредитний ліміт: попередження/заборона за налаштуванням", async ({ page, desk, api, admin, tag }) => {
		const sale = await S.make_sale(api, tag, { stock: 10 });
		await admin.update("Counterparty Contract", sale.contract.name, { credit_limit: 300 });
		// борг покупця 240 уже є; нова накладна на 240: 240 + 240 > 300
		await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true });
		const shipment = await S.make_shipment(api, sale, [{ qty: 2, price: 100 }]);
		// docs/контрагенти/договори-контрагентів.md:186 — «Перевищено ліміт заборгованості за договором „{д}“: борг {б} {в}, ліміт {л} {в}»
		const text = /Перевищено ліміт заборгованості за договором „[^“]+“: борг [\d\s.,]+\S*,? ліміт 300/;
		await desk.open();

		const old = await S.set_settings(admin, { credit_limit_control: "Заборона" });
		try {
			await test.step("«Заборона»: проведення відхилено з текстом про ліміт", async () => {
				await desk.open_form("Sales Shipment", shipment.name);
				const res = await S.try_post(desk);
				expect(res.posted, "проведення понад ліміт").toBe(false);
				expect(res.messages.join(" | ")).toMatch(text);
				await S.close_messages(page);
				expect((await api.get_doc("Sales Shipment", shipment.name)).docstatus).toBe(0);
			});
			await test.step("«Попередження»: проведено, показано попередження", async () => {
				await S.set_settings(admin, { credit_limit_control: "Попередження" });
				await desk.open_form("Sales Shipment", shipment.name);
				const res = await S.try_post(desk);
				expect(res.posted, `проведення з попередженням: ${res.messages.join(" | ")}`).toBe(true);
				expect(res.messages.join(" | "), "попередження про ліміт").toMatch(text);
				await S.close_messages(page);
				expect(await S.debt(api, sale)).toBe(480);
			});
		} finally {
			await S.set_settings(admin, old);
		}
	});
});

test("PRD-08 Акт виконаних робіт: послуги, без руху складу, борг", async ({ page, desk, api, tag }) => {
	// BUG PRD-02-1: форма на підставі без рядків підстави — docs/тестування/дефекти/PRD-02-1.md
	test.fail(true, "BUG PRD-02-1");
	const sale = await S.make_sale(api, tag, { item_type: "service" });
	const order = await S.make_order(api, sale, [{ qty: 2, price: 500 }]);
	await desk.open();
	await desk.open_form("Customer Order", order.name);
	await S.create_on_basis(desk, "Акт виконаних робіт");
	await expect.poll(() => page.evaluate(() => cur_frm.doctype)).toBe("Service Act");
	// рядки типу «Послуга» з невиконаним залишком (docs/продажі/замовлення-покупця.md:1063)
	await rows_on_basis(page, [{ item: sale.item.name, qty: 2, price: 500, amount: 1000, vat_amount: 200, total: 1200 }], BASIS.act, order.name, "services");
	expect(await desk.value("customer_order")).toBe(order.name);
	await business_line(desk, api, sale);
	await post(desk);
	const name = await desk.value("name");
	// docs/продажі/акт-виконаних-робіт.md:296-316: продажі, замовлення (видаток), борг покупця; регістр «Запаси» не рухається
	expect(await S.movements(api, "Stock", { registrar: name }), "рух складу").toEqual([]);
	expect(await S.debt(api, sale), "борг покупця").toBe(1200);
	expect(await S.balance(api, "Customer Orders Register", { customer_order: order.name }), "замовлення виконано").toBe(0);
	const sales = await S.movements(api, "Sales Register", { sales_document: name });
	expect(sales.map((m) => [m.item, m.qty, m.amount, m.vat_amount])).toEqual([[sale.item.name, 2, 1000, 200]]);
});

test("PRD-09 Повернення від покупця: на підставі накладної, повернення на склад, зменшення боргу", async ({ page, desk, api, tag }) => {
	// BUG PRD-02-1: форма на підставі без рядків підстави — docs/тестування/дефекти/PRD-02-1.md
	test.fail(true, "BUG PRD-02-1");
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const shipment = await S.make_shipment(api, sale, [{ qty: 3, price: 100 }], { post: true });
	expect((await S.stock(api, sale)).total).toBe(7);
	expect(await S.debt(api, sale)).toBe(360);
	await desk.open();
	await desk.open_form("Sales Shipment", shipment.name);
	await S.create_on_basis(desk, "Повернення від покупця");
	await expect.poll(() => page.evaluate(() => cur_frm.doctype)).toBe("Customer Return");
	// А9: кількість = відвантажено − повернено, ціна і ПДВ з рядка підстави (docs/продажі/повернення-від-покупця.md:88)
	await rows_on_basis(page, [{ item: sale.item.name, qty: 3, price: 100, amount: 300, vat_amount: 60, total: 360 }], BASIS.return, shipment.name);
	const doc = await desk.doc();
	expect([doc.base_shipment, doc.counterparty, doc.contract, doc.warehouse]).toEqual([shipment.name, sale.counterparty.name, sale.contract.name, shipment.warehouse]);
	await business_line(desk, api, sale);
	await post(desk);
	const name = await desk.value("name");
	// повернення на склад (прихід «Запаси»), зменшення боргу (видаток «Розрахунки з покупцями»), сторно продажів (doc:346-380)
	expect(await S.balance(api, "Stock", { registrar: name }), "повернуто на склад").toBe(3);
	expect((await S.stock(api, sale)).total, "залишок складу").toBe(10);
	expect(await S.debt(api, sale), "борг покупця").toBe(0);
	expect(await S.balance(api, "Sales Register", { item: sale.item.name }), "продано мінус повернено").toBe(0);
});

test("PRD-10 Редагування проведеного документа: зміна кількості перепроводить, журнал змін фіксує", async ({ page, desk, api, tag }) => {
	// BUG PRD-10-1: зміна кількості в рядку не перераховує суми — docs/тестування/дефекти/PRD-10-1.md
	test.fail(true, "BUG PRD-10-1");
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const shipment = await S.make_shipment(api, sale, [{ qty: 3, price: 100 }], { post: true });
	await desk.open();
	await desk.open_form("Sales Shipment", shipment.name);
	await S.goto_field(desk, "inventory");
	await desk.fill_cell("inventory", 1, "qty", 2);
	await desk.idle();
	// А2 після зміни кількості: 200 / 40 / 240 (docs/продажі/видаткова-накладна.md:120, замовлення-покупця.md:141)
	await soft.poll(() => form_rows(page, ["qty", "amount", "vat_amount", "total"]), { message: "суми рядка після зміни кількості" }).toEqual([{ qty: 2, amount: 200, vat_amount: 40, total: 240 }]);
	await S.set_model(page, { rows: [{ amount: 200, vat_amount: 40, total: 240 }], header: { document_amount: 240, vat_amount: 40 } });

	await test.step("«Провести» проведеного документа — перепроведення на місці", async () => {
		// П17: запис проведеного = перепроведення, рухи переписуються одним кроком (docs/продажі/видаткова-накладна.md:614)
		await S.form_button(desk, "repost_post").click();
		const yes = page.locator(".modal.show .btn-primary").filter({ visible: true }).first();
		await expect.poll(async () => {
			if (await yes.isVisible().catch(() => false)) await yes.click().catch(() => {});
			return page.evaluate(() => cur_frm.doc.docstatus === 1 && !cur_frm.is_dirty());
		}, { timeout: 30000 }).toBe(true);
		await desk.idle();
		const doc = await api.get_doc("Sales Shipment", shipment.name);
		expect([doc.docstatus, doc.inventory[0].qty, doc.document_amount]).toEqual([1, 2, 240]);
		expect(await S.balance(api, "Stock", { registrar: shipment.name }), "рухи «Запаси» переписано").toBe(-2);
		expect(await S.balance(api, "Sales Register", { sales_document: shipment.name }), "рухи «Продажі» переписано").toBe(2);
		expect(await S.debt(api, sale), "борг за новою сумою").toBe(240);
	});

	await test.step("журнал змін: кількість 3 → 2", async () => {
		const versions = await api.list("Version", { filters: { ref_doctype: "Sales Shipment", docname: shipment.name }, fields: ["data"] });
		const changed = versions.flatMap((v) => JSON.parse(v.data).row_changed || []).flatMap(([table, , , changes]) => (table === "inventory" ? changes : []));
		expect(changed.map(([f, a, b]) => [f, Number(a), Number(b)]), "зміна кількості в журналі змін").toContainEqual(["qty", 3, 2]);
		await S.form_button(desk, "more").click();
		await page.locator(".bo-menu-item").filter({ visible: true }).filter({ hasText: "Історія змін" }).first().click();
		await desk.idle();
		await expect(page.locator(".bo-win.is-active, .modal.show").filter({ hasText: /Кількість/ }).first(), "історія змін показує зміну кількості").toBeVisible();
	});
});

test("PRD-11 Скасування проведення / позначка на видалення: рухи зникають, звіти оновлюються", async ({ page, desk, api, tag }) => {
	// BUG PRD-11-1: «Скасувати проведення» остаточно скасовує документ, а не робить його непроведеним — docs/тестування/дефекти/PRD-11-1.md
	test.fail(true, "BUG PRD-11-1");
	// BUG PRD-11-2: у формі документа немає команди «Позначити на видалення» — docs/тестування/дефекти/PRD-11-2.md
	test.fail(true, "BUG PRD-11-2");
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const shipment = await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true });
	const { from, to } = S.month_period();
	const closing = async () => (await S.report(desk, "Stock Balance Report", { date_from: from, date_to: to, item: [sale.item.name], warehouse: [sale.r.warehouse] })).find((x) => x.drill_item === sale.item.name && x.indent === 1)?.closing_qty;
	await desk.open();
	expect(await closing(), "звіт залишків до скасування").toBe(8);
	await desk.close_all();

	await test.step("«Скасувати проведення»: рухи зникають, документ непроведений", async () => {
		await desk.open_form("Sales Shipment", shipment.name);
		await S.form_button(desk, "unpost").click();
		const dialog = page.locator(".modal.show").filter({ visible: true }).last();
		await expect(dialog).toBeVisible();
		await dialog.getByRole("button", { name: "Так", exact: true }).click();
		await desk.idle();
		for (const register of ["Stock", "Sales Register", "Customer Settlements"]) expect(await S.movements(api, register, { registrar: shipment.name }), `рухи «${register}»`).toEqual([]);
		expect((await S.stock(api, sale)).total).toBe(10);
		expect(await S.debt(api, sale)).toBe(0);
		// скасування проведення: Проведений → Чернетка (не проведений), документ можна змінити й провести знову
		// (docs/продажі/видаткова-накладна.md:618, docs/компанія/введення-початкових-залишків.md:1462)
		expect.soft((await api.get_doc("Sales Shipment", shipment.name)).docstatus, "документ непроведений (чернетка)").toBe(0);
		await expect.soft(S.form_button(desk, "post"), "команда «Провести» після скасування").toBeVisible();
	});

	await test.step("звіт залишків оновлено", async () => {
		await desk.close_all();
		expect(await closing(), "звіт залишків після скасування").toBe(10);
		await desk.close_all();
	});

	await test.step("«Позначити на видалення» проведеного: рухи видаляються, позначка встановлена", async () => {
		// docs/адміністрування/видалення-позначених.md:22-26 — команда у формі; позначка проведеного скасовує проведення
		const marked = await S.make_shipment(api, sale, [{ qty: 1, price: 100 }], { post: true });
		await desk.open_form("Sales Shipment", marked.name);
		await S.form_button(desk, "more").click();
		const command = page.locator(".bo-menu-item").filter({ visible: true }).filter({ hasText: "Позначити на видалення" }).first();
		await expect.soft(command, "команда «Позначити на видалення»").toBeVisible();
		if (!(await command.isVisible().catch(() => false))) return;
		await command.click();
		const yes = page.locator(".modal.show").getByRole("button", { name: "Так", exact: true });
		if (await yes.isVisible({ timeout: 3000 }).catch(() => false)) await yes.click();
		await desk.idle();
		const doc = await api.get_doc("Sales Shipment", marked.name);
		expect([doc.deletion_mark, doc.docstatus]).toEqual([1, 0]);
		expect(await S.movements(api, "Stock", { registrar: marked.name })).toEqual([]);
	});
});

test("PRD-12 Комісія: передача комісіонеру і звіт комісіонера", async ({ page, desk, api, admin, tag }) => {
	// BUG PRD-12-1: ціна в звіті комісіонера — з ПДВ, а не ціна передачі — docs/тестування/дефекти/PRD-12-1.md
	test.fail(true, "BUG PRD-12-1");
	// BUG PRD-12-2: період звіту комісіонера не заповнюється — docs/тестування/дефекти/PRD-12-2.md
	test.fail(true, "BUG PRD-12-2");
	// BUG PRD-12-3: «Винагорода, %» звіту не береться з договору — docs/тестування/дефекти/PRD-12-3.md
	test.fail(true, "BUG PRD-12-3");
	// BUG PRD-12-4: винагорода і «До сплати» в шапці звіту — 0 — docs/тестування/дефекти/PRD-12-4.md
	test.fail(true, "BUG PRD-12-4");
	const old = await S.set_settings(admin, { use_commission_out: 1 });
	try {
		const sale = await S.make_sale(api, tag, { stock: 10, contract: { contract_kind: "with_commission_agent", commission_percent: 10 } });
		const transfer = await S.make_shipment(api, sale, [{ qty: 4, price: 100 }], { values: { operation_kind: "commission_transfer" } });
		const transferred = () => S.balance(api, "Consignment Stock", { counterparty: sale.counterparty.name, kind: "transferred" });
		await desk.open();

		await test.step("передача на комісію: запаси переходять у «передані комісіонеру», виручки і боргу немає", async () => {
			await desk.open_form("Sales Shipment", transfer.name);
			await post(desk);
			// docs/продажі/видаткова-накладна.md:18, 527-542, 578-583
			expect((await S.stock(api, sale)).total, "власний склад 10 − 4").toBe(6);
			expect(await transferred(), "передано комісіонеру").toBe(4);
			expect(await S.movements(api, "Sales Register", { sales_document: transfer.name }), "продажі").toEqual([]);
			expect(await S.debt(api, sale), "борг комісіонера").toBe(0);
		});

		await test.step("звіт комісіонера на підставі передачі: виручка, винагорода, борг комісіонера", async () => {
			await S.create_on_basis(desk, "Звіт комісіонера");
			await expect.poll(() => page.evaluate(() => cur_frm.doctype)).toBe("Commission Agent Report");
			// комісіонер, договір, передані позиції; ціна — ціна передачі (docs/продажі/звіт-комісіонера.md:84, 247, 330-337)
			await expect_rows(page, [{ item: sale.item.name, qty: 4 }]);
			expect.soft(await form_rows(page, ["price"]), "ціна продажу = ціна передачі").toEqual([{ price: 100 }]);
			const doc = await desk.doc();
			expect([doc.counterparty, doc.contract]).toEqual([sale.counterparty.name, sale.contract.name]);
			// «Винагорода, %» — з договору (doc:175)
			expect.soft(doc.commission_percent, "винагорода з договору").toBe(10);
			const rows = await form_rows(page, ["total"]);
			await S.set_model(page, { header: { commission_percent: 10 }, rows: rows.map((x) => ({ row_commission_percent: 10, row_commission_amount: S.r2(x.total * 0.1) })) });
			// період — перший і останній день попереднього місяця (doc:140)
			const today = new Date(S.month_period().from);
			const prev = { from: new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth() - 1, 1)).toISOString().slice(0, 10), to: new Date(Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), 0)).toISOString().slice(0, 10) };
			expect.soft([doc.period_from, doc.period_to], "період звіту за замовчуванням").toEqual([prev.from, prev.to]);
			await S.set_model(page, { header: { period_from: prev.from, period_to: prev.to } });
			await business_line(desk, api, sale);
			await post(desk);
			const report = await api.get_doc("Commission Agent Report", await desk.value("name"));
			// А12: винагорода рядка = всього × % / 100; шапка: винагорода = Σ рядків, до сплати = продаж − винагорода (doc:86, 200)
			const commission = S.r2(report.inventory.reduce((sum, x) => sum + x.row_commission_amount, 0));
			expect(commission, "винагорода рядків").toBe(S.r2(report.inventory.reduce((sum, x) => sum + x.total, 0) * 0.1));
			expect.soft([report.commission_amount, report.payable_amount], "винагорода і «До сплати» в шапці").toEqual([commission, S.r2(report.document_amount - commission)]);
			// рухи: передані вибувають, продажі, борг комісіонера = до сплати (doc:295-311)
			expect(await transferred(), "передані після звіту").toBe(0);
			expect(await S.balance(api, "Sales Register", { sales_document: report.name }), "продано").toBe(4);
			expect(await S.debt(api, sale), "борг комісіонера = до сплати").toBe(S.r2(report.document_amount - commission));
		});
	} finally {
		await S.set_settings(admin, old);
	}
});

test("PRD-13 Робоче місце менеджера: список замовлень, статуси, швидкі дії", async ({ page, desk, api, tag }) => {
	// BUG PRD-13-1: відбір за контрагентом дає помилку сервера — docs/тестування/дефекти/PRD-13-1.md
	test.fail(true, "BUG PRD-13-1");
	// BUG PRD-13-2: у списку коди контрагента і стану замість назв — docs/тестування/дефекти/PRD-13-2.md
	test.fail(true, "BUG PRD-13-2");
	// BUG PRD-13-3: для вибраного замовлення немає швидких дій — docs/тестування/дефекти/PRD-13-3.md
	test.fail(true, "BUG PRD-13-3");
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const order = await S.make_order(api, sale, [{ qty: 5, price: 100, reserve: 3 }], { state: await state_name(api, STATE.in_progress) });
	await S.ship_order(api, sale, order, 2);
	await desk.open();
	const win = await desk.menu("sales", "Робоче місце менеджера");
	await expect(win.locator(".smw-list table")).toBeVisible();

	await test.step("відбір за контрагентом", async () => {
		const input = win.locator('.page-form .frappe-control[data-fieldname="counterparty"] input');
		await input.click();
		await input.pressSequentially(sale.counterparty.counterparty_name, { delay: 20 });
		await page.locator("[role=listbox] [role=option], .awesomplete li").filter({ visible: true }).filter({ hasText: sale.counterparty.counterparty_name }).first().click();
		await desk.idle();
		expect.soft(await S.messages(page), "повідомлення після відбору").toEqual([]);
		await S.close_messages(page);
		await expect.soft(win.locator(".smw-list tbody tr"), "лише замовлення контрагента").toHaveCount(1);
	});

	const row = win.locator(`.smw-list tr[data-name="${order.name}"]`);
	await test.step("рядок замовлення: контрагент, стан, сума, % відвантаження", async () => {
		await expect(row).toBeVisible();
		// docs/продажі/робоче-місце-менеджера.md:66 — Номер, Дата, Контрагент, Стан (колір), Сума, % відвантаження, % оплати…
		await expect.soft(row, "назва контрагента").toContainText(sale.counterparty.counterparty_name);
		await expect.soft(row, "стан").toContainText(STATE.in_progress);
		await expect(row).toContainText(/600[.,]00/);
		await expect(row).toContainText(/40\s?%/);
	});

	await test.step("панель вибраного замовлення і швидка дія «Відвантажити»", async () => {
		await row.click();
		await desk.idle();
		const panel = win.locator(".smw-panel");
		await expect(panel).toContainText("Запаси з резервом");
		await expect.soft(panel, "номенклатура рядка").toContainText(sale.item.item_name);
		// команда «Відвантажити» — накладна на підставі з невідвантаженим залишком (doc:72-82)
		const ship = win.locator(".smw-commands [data-command]").filter({ hasText: "Відвантажити" });
		await expect.soft(ship, "команда «Відвантажити»").toBeVisible();
		if (!(await ship.isVisible().catch(() => false))) return;
		await ship.click();
		await expect.poll(() => page.evaluate(() => window.cur_frm && cur_frm.doctype)).toBe("Sales Shipment");
		await desk.form_ready();
		expect(await desk.value("customer_order")).toBe(order.name);
		await expect_rows(page, [{ item: sale.item.name, qty: 3 }]);
	});
});

test("PRD-14 Звіти: продажі, валовий прибуток, аналіз замовлень — суми збігаються з проведеними документами", async ({ page, desk, api, tag }) => {
	// BUG PRD-14-1: звіти відкриваються без періоду за замовчуванням і дають помилку — docs/тестування/дефекти/PRD-14-1.md
	test.fail(true, "BUG PRD-14-1");
	// BUG PRD-14-2: «Аналіз замовлень» з відбором за контрагентом — помилка сервера — docs/тестування/дефекти/PRD-14-2.md
	test.fail(true, "BUG PRD-14-2");
	// BUG PRD-14-3: «Аналіз замовлень» не показує замовлено / відвантажено / залишок / % — docs/тестування/дефекти/PRD-14-3.md
	test.fail(true, "BUG PRD-14-3");
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const order = await S.make_order(api, sale, [{ qty: 5, price: 100, reserve: 5 }]);
	const shipment = await S.ship_order(api, sale, order, 2);
	const { from, to } = S.month_period();
	await desk.open();

	await test.step("Продажі: кількість, сума без ПДВ, ПДВ, сума з ПДВ", async () => {
		await S.report(desk, "Sales Report");
		// період за замовчуванням: з першого дня поточного місяця до сьогодні (docs/продажі/звіт-продажі.md:19-20)
		expect.soft(await S.report_filter(page, "date_from"), "початок періоду за замовчуванням").toBe(from);
		const rows = await S.report(desk, "Sales Report", { date_from: from, date_to: to, item: [sale.item.name] });
		const total = rows.find((x) => x.kind === "total");
		expect(total && [total.qty, total.amount, total.vat_amount, total.amount_with_vat], "підсумок звіту").toEqual([2, 200, 40, 240]);
		expect(S.r2(total.gross_profit), "прибуток = сума − собівартість").toBe(S.r2(total.amount - total.cost));
		await desk.close_all();
	});

	await test.step("Валовий прибуток: виручка, собівартість, прибуток", async () => {
		await S.report(desk, "Gross Profit Report");
		expect.soft(await S.report_filter(page, "date_from"), "початок періоду за замовчуванням").toBe(from);
		const rows = await S.report(desk, "Gross Profit Report", { date_from: from, date_to: to, item: sale.item.name });
		const row = rows.find((x) => x.item === sale.item.name);
		expect(row && [row.revenue, row.qty], "виручка без ПДВ і кількість").toEqual([200, 2]);
		expect(S.r2(row.gross_profit)).toBe(S.r2(row.revenue - row.cost));
		await desk.close_all();
	});

	await test.step("Аналіз замовлень: замовлено, відвантажено, залишок, %", async () => {
		await S.report(desk, "Customer Orders Analysis");
		expect.soft(await S.report_filter(page, "date_from"), "початок періоду за замовчуванням").toBe(from);
		await S.close_messages(page);
		const rows = await S.report(desk, "Customer Orders Analysis", { date_from: from, date_to: to });
		const row = rows.find((x) => x.order === order.name);
		expect(row?.order_amount, "сума замовлення").toBe(600);
		// docs/продажі/звіт-аналіз-замовлень.md:42-52
		expect.soft({ ordered_qty: row.ordered_qty, shipped_qty: row.shipped_qty, unshipped_qty: row.unshipped_qty, shipped_percent: row.shipped_percent, shipped_amount: row.shipped_amount }, "виконання замовлення")
			.toEqual({ ordered_qty: 5, shipped_qty: 2, unshipped_qty: 3, shipped_percent: 40, shipped_amount: shipment.document_amount });
		// відбір за контрагентом (doc:24)
		const mine = await S.report(desk, "Customer Orders Analysis", { counterparty: [sale.counterparty.name] });
		expect.soft(await S.messages(page), "повідомлення звіту з відбором за контрагентом").toEqual([]);
		expect.soft(mine.filter((x) => x.order).map((x) => x.order), "замовлення контрагента").toEqual([order.name]);
	});
});

test("PRD-15 Друк накладної й рахунку: реквізити, сума прописом", async ({ page, desk, api, tag }) => {
	// BUG PRD-15-1: друк видаткової накладної за замовчуванням — форма передачі на комісію — docs/тестування/дефекти/PRD-15-1.md
	test.fail(true, "BUG PRD-15-1");
	// BUG PRD-15-2: друковані форми у виборі — ідентифікатори замість назв — docs/тестування/дефекти/PRD-15-2.md
	test.fail(true, "BUG PRD-15-2");
	// BUG PRD-15-3: друкована форма «Рахунок на оплату» — помилка PrintFormatError — docs/тестування/дефекти/PRD-15-3.md
	test.fail(true, "BUG PRD-15-3");
	const sale = await S.make_sale(api, tag, { stock: 10 });
	const org = await api.get_doc("Organization", sale.r.organization);
	const shipment = await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true });
	const order = await S.make_order(api, sale, [{ qty: 3, price: 125.5 }]);
	const invoice = await api.call("hivefirm.sales.doctype.customer_order.customer_order_basis.make_sales_invoice", { source_name: order.name });
	invoice.bank_account = invoice.bank_account || (await api.exists("Bank Account", { title: DATA.bank_account }));
	invoice.due_date = invoice.due_date || invoice.posting_date;
	const posted_invoice = await api.submit(invoice);
	const preview = () => page.frames().find((f) => f.url() === "about:srcdoc");
	const printed = async () => {
		await expect.poll(async () => (await preview()?.evaluate(() => document.body.innerText).catch(() => "")) || "", { timeout: 30000 }).not.toBe("");
		await desk.idle();
		return preview().evaluate(() => document.body.innerText.replace(/[ \t]+/g, " "));
	};
	const choose_format = async (id, name) => {
		const input = desk.active().locator('.frappe-control[data-fieldname="print_format"] input');
		await input.click();
		await input.fill("");
		const options = page.locator("[role=listbox] [role=option], .awesomplete li").filter({ visible: true });
		await expect(options.first()).toBeVisible();
		// назви друкованих форм — як у docs (видаткова-накладна.md:636, рахунок-на-оплату.md:384)
		await expect.soft(options.filter({ hasText: name }).first(), `форма «${name}» у виборі`).toBeVisible();
		await input.fill(id);
		await options.filter({ hasText: new RegExp(`^\\s*${id}(\\s|$)`) }).first().click();
		await desk.idle();
	};
	await desk.open();

	await test.step("видаткова накладна", async () => {
		await desk.open_form("Sales Shipment", shipment.name);
		await S.form_button(desk, "print").click();
		await expect(desk.active()).toHaveAttribute("data-key", `print/Sales Shipment/${shipment.name}`);
		// форма за замовчуванням для виду «Продаж» — «Видаткова накладна»
		expect.soft(await printed(), "друк за замовчуванням").toContain(`Видаткова накладна № ${shipment.name}`);
		await choose_format("sales_shipment", "Видаткова накладна");
		await expect.poll(printed).toContain(`Видаткова накладна № ${shipment.name}`);
		const text = await printed();
		// реквізити, перелік, ціни, ПДВ, сума прописом (docs/продажі/видаткова-накладна.md:638)
		for (const part of [org.full_name || org.title, `ЄДРПОУ: ${org.edrpou}`, sale.counterparty.counterparty_name, sale.item.item_name, "240.00", "Двісті сорок гривень 00 копійок"]) expect(text, "друк накладної").toContain(part);
		await desk.close_all();
	});

	await test.step("рахунок на оплату", async () => {
		await desk.open_form("Sales Invoice for Payment", posted_invoice.name);
		await S.form_button(desk, "print").click();
		await expect(desk.active()).toHaveAttribute("data-key", `print/Sales Invoice for Payment/${posted_invoice.name}`);
		// форма за замовчуванням — «Рахунок на оплату» (docs/продажі/рахунок-на-оплату.md:384)
		expect.soft(await printed(), "друк рахунку за замовчуванням").toContain("Рахунок на оплату");
		await choose_format("Invoice for Payment", "Рахунок на оплату");
		await soft.poll(printed, { message: "друкована форма «Рахунок на оплату» (BUG PRD-15-3)" }).toMatch(/^(?![\s\S]*Комерційна пропозиція)[\s\S]*Рахунок/);
		if (/Комерційна пропозиція/.test(await printed())) return;
		const text = await printed();
		const account = await api.get_doc("Bank Account", posted_invoice.bank_account);
		// реквізити організації й покупця, банківський рахунок, рядки, ПДВ, сума прописом (docs/продажі/рахунок-на-оплату.md:384)
		for (const part of [posted_invoice.name, org.full_name || org.title, String(org.edrpou), account.iban, sale.counterparty.counterparty_name, "451.80"]) expect(text, "друк рахунку").toContain(part);
		expect(text).toMatch(/Чотириста п.ятдесят одна гривня 80 копійок/);
	});
});
