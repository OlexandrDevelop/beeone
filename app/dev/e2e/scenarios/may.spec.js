// Розділ 12 «Майно» docs/тестування/сценарії-e2e.md (MAY-01…MAY-04).
// Очікування — з docs/майно (прийняття-до-обліку.md, нарахування-амортизації.md, переміщення-майна.md, списання-майна.md, інвентаризація-майна.md,
// звіт-відомість-майна.md, регістр-майно.md), docs/бухоблік/проводки-документів.md (ПОМ, НА, СМ) і docs/фінанси/регістр-управлінський.md (УП-ПОМ, УП-НА, УП-СМ).
// Дані — через API з унікальним tag, окрема організація кожного сценарію (з бухобліком від минулого-1 місяця); облік майна вмикається на час сценарію
// і вимикається в кінці; основний документ сценарію користувач заповнює і проводить у формі, звіти відкриває в браузері.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs, make_item, make_contract, make_supplier, post_purchase_receipt, round2 } = require("../lib/data");
const S = require("../lib/sales");
const F = require("../lib/fin");

// «Облік майна» is on for the scenario and put back when it ends, whatever the result
async function with_assets(admin, run) {
	const old = await S.set_settings(admin, { use_fixed_assets: 1 });
	try {
		return await run();
	} finally {
		await S.set_settings(admin, old);
	}
}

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

// a Link field of the form wherever it is (on any tab): the user picks the value
async function pick(desk, field, text) {
	await desk.show_field(field);
	await desk.fill_link(field, text);
}

// a department of the test (Business Unit «Підрозділ»)
const make_department = (api, tag, suffix = "") => api.insert({ doctype: "Business Unit", title: `Підрозділ ${tag}${suffix}`, unit_type: "department" });

// the data of an asset scenario: an organization with a ledger from the month before the period, 2 items of stock at 600 on its warehouse
// (the stock the asset is made from), a fixed asset (straight line, 12 months) and the references of the documents
async function make_assets(api, admin, tag, { stock = 2, price = 600, life = 12 } = {}) {
	const e = F.earlier();
	const org = await F.make_ledger_org(admin, tag, { since: e.from });
	const r = await refs(api);
	const supplier = await make_supplier(api, tag);
	const contract = await make_contract(api, supplier.counterparty.name, org.name, { contract_kind: "with_supplier" });
	const item = await make_item(api, tag);
	await post_purchase_receipt(api, tag, { counterparty: supplier.counterparty, contract }, [{ item: item.name, qty: stock, price }], {
		organization: org.name, contract: contract.name, posting_date: e.day, supplier_date: e.day,
	});
	const asset = await api.insert({ doctype: "Fixed Asset", title: `Верстат ${tag}`, asset_group: "machinery", inventory_number: tag.replace("E2E-", "І"), depreciation_method: "straight_line", useful_life_months: life });
	const item_depreciation = await api.exists("Income Expense Item", { predefined_id: "depreciation" });
	const line = await api.exists("Business Line", { predefined_id: "main_activity" });
	return { e, org, r, item, asset, item_depreciation, line, price, life };
}

// a row of «Прийняття до обліку майна» for the asset of the data
const acquisition_row = (d, values = {}) => ({
	asset: d.asset.name, item: d.item.name, uom: d.r.uom, qty: 1, cost: d.price, commissioning_date: d.e.day, depreciation_method: "straight_line", useful_life_months: d.life,
	income_expense_item: d.item_depreciation, business_line: d.line, ...values,
});

// «Прийняття до обліку майна» from the stock, posted through the API, dated the 10th of the earlier month
const post_acquisition = (api, d, values = {}) =>
	api.submit({ doctype: "Asset Acquisition", posting_date: d.e.day, operation_kind: "from_inventory", organization: d.org.name, department: d.r.department, warehouse: d.r.warehouse, assets: [acquisition_row(d)], ...values });

// the balance of the register «Майно» of an asset by the department: { cost, depreciation, qty }
async function asset_balance(api, asset, filters = {}) {
	const rows = await api.list("Asset Balance", { filters: { asset, ...filters }, fields: ["cost", "depreciation", "qty"] });
	const sum = (f) => round2(rows.reduce((s, x) => s + (x[f] || 0), 0));
	return { cost: sum("cost"), depreciation: sum("depreciation"), qty: sum("qty") };
}

test("MAY-01 Прийняття до обліку: актив із запасів, регістр «Майно», списання запасу, проводки", async ({ page, desk, api, admin, tag }) => {
	test.fail(true, "BUG MAY-01-1");
	test.fail(true, "BUG MAY-01-2");
	test.fail(true, "BUG MAY-01-3");
	test.fail(true, "BUG MAY-01-4");
	await with_assets(admin, async () => {
		const d = await make_assets(api, admin, tag);
		let name;
		await desk.open();
		await test.step("нова форма «Прийняття до обліку майна»: вид «Із запасів», підрозділ, склад, актив 1 шт. із запасу", async () => {
			await desk.new_doc("Asset Acquisition");
			await set_organization(desk, d.org);
			expect(await desk.value("operation_kind"), "вид операції за замовчуванням").toBe("from_inventory");
			await pick(desk, "department", DATA.department);
			await pick(desk, "warehouse", DATA.warehouse);
			await desk.show_field("assets");
			await desk.add_row("assets");
			await desk.fill_cell("assets", 1, "asset", d.asset.title, { link: true });
			await desk.fill_cell("assets", 1, "cost", d.price);
			// the grid shows only the asset, the cost and the date: the other columns of the row (item, quantity, method, term, item, line) are in the row form
			await desk.model_set({ item: d.item.name, uom: d.r.uom, qty: 1, commissioning_date: d.e.day, depreciation_method: "straight_line", useful_life_months: d.life, income_expense_item: d.item_depreciation, business_line: d.line }, "assets", 1);
			await drop_empty(desk, "assets", "asset");
		});
		await test.step("запис і проведення: первісна вартість 600 = середня вартість запасу × кількість; сума документа", async () => {
			name = await desk.write();
			await desk.post();
			const doc = await api.get_doc("Asset Acquisition", name);
			expect(doc.docstatus).toBe(1);
			expect(doc.assets.map((x) => [x.asset, x.cost])).toEqual([[d.asset.name, d.price]]);
			// BUG MAY-01-1: «Первісна вартість» документа (Σ cost рядків) не обчислюється — після запису 0 — docs/тестування/дефекти/MAY-01-1.md
			expect.soft(doc.total_cost, "BUG MAY-01-1: сума документа = Σ первісної вартості (docs/майно/прийняття-до-обліку.md:65)").toBe(d.price);
		});
		await test.step("регістр «Майно»: Прихід 600, знос 0, 1 шт. у підрозділі; актив «В експлуатації»", async () => {
			const rows = await api.list("Asset Balance", { filters: { registrar: name }, fields: ["asset", "department", "cost", "depreciation", "qty", "direction"] });
			expect(rows).toEqual([{ asset: d.asset.name, department: d.r.department, cost: d.price, depreciation: 0, qty: 1, direction: "receipt" }]);
			expect((await api.get_doc("Fixed Asset", d.asset.name)).asset_state).toBe("in_use");
		});
		await test.step("запаси: Видаток 1 шт. на суму первісної вартості", async () => {
			const stock = await api.list("Stock", { filters: { registrar: name }, fields: ["item", "qty", "amount", "direction"] });
			expect(stock).toEqual([{ item: d.item.name, qty: -1, amount: -d.price, direction: "expense" }]);
			const balance = await F.register_total(api, "Stock", { organization: d.org.name, item: d.item.name }, "qty");
			expect(balance, "залишок запасу: 2 − 1").toBe(1);
		});
		await test.step("параметри амортизації з місяця документа; проводки УП-ПОМ-1 (Дт 40 Кт 20.1) і ПОМ-1 (Дт рахунок групи НА Кт 281)", async () => {
			const params = await api.list("Asset Depreciation Params", { filters: { asset: d.asset.name }, fields: ["valid_from", "depreciation_method", "useful_life_months", "department"] });
			expect(params).toEqual([{ valid_from: `${new Date().toLocaleDateString("sv-SE", { timeZone: "Europe/Kyiv" }).slice(0, 8)}01`, depreciation_method: "straight_line", useful_life_months: d.life, department: d.r.department }]);
			expect(await F.management_entries(api, name)).toEqual([{ dr: "40", cr: "20.1", amount: d.price }]);
			expect(await F.ledger_entries(api, name)).toEqual([{ rule: "ПОМ-1", dr: expect.stringMatching(/^1[0-2]\d$/), cr: "281", amount: d.price }]);
		});
		await test.step("перевірки: актив уже прийнято; запасу недостатньо; первісна вартість більша за нуль", async () => {
			const again = await F.refused(api.submit({ doctype: "Asset Acquisition", operation_kind: "from_inventory", organization: d.org.name, department: d.r.department, warehouse: d.r.warehouse, assets: [acquisition_row(d, { qty: 1 })] }));
			// BUG MAY-01-2: актив, уже прийнятий до обліку, приймається вдруге (проведення без помилки) — docs/тестування/дефекти/MAY-01-2.md
			expect.soft(again ?? "(проведено без помилки)", "BUG MAY-01-2: «Актив … вже прийнято до обліку»").toMatch(/вже прийнято до обліку/);
			const second = await api.insert({ doctype: "Fixed Asset", title: `Верстат-2 ${tag}`, asset_group: "machinery", depreciation_method: "straight_line", useful_life_months: 12 });
			// the test user has «Керівник» (it adds «Negative Stock Poster», docs/продажі/видаткова-накладна.md:652): the control of the stock is checked by an accountant
			const accountant = await S.user_with_roles(admin, `e2e-may-${tag.toLowerCase()}@hivefirm.test`, ["Бухгалтер-обліковець"]);
			const too_much = await F.refused(accountant.submit({ doctype: "Asset Acquisition", operation_kind: "from_inventory", organization: d.org.name, department: d.r.department, warehouse: d.r.warehouse, assets: [acquisition_row(d, { asset: second.name, qty: 5 })] }));
			// BUG MAY-01-3: прийняття 5 шт. при залишку запасу 0 проводиться без помилки (запас йде в мінус) — docs/тестування/дефекти/MAY-01-3.md
			expect.soft(too_much ?? "(проведено без помилки)", "BUG MAY-01-3: «Недостатньо запасу …»").toMatch(/Недостатньо запасу/);
			const zero = await F.refused(api.insert({ doctype: "Asset Acquisition", operation_kind: "from_inventory", organization: d.org.name, department: d.r.department, warehouse: d.r.warehouse, assets: [acquisition_row(d, { asset: second.name, cost: 0 })] }));
			// BUG MAY-01-4: рядок з первісною вартістю 0 записується без помилки — docs/тестування/дефекти/MAY-01-4.md
			expect.soft(zero ?? "(записано без помилки)", "BUG MAY-01-4: «Первісна вартість … має бути більшою за нуль»").toMatch(/більшою за нуль/);
		});
	});
});

// three assets of an organization for the depreciation: straight line 12 months and 100 % at once, both accepted before the period, and
// one accepted in the month of the period (it is not depreciated yet); returns { d, a, once, late }
async function make_three(api, admin, tag) {
	const p = F.period();
	const d = await make_assets(api, admin, tag, { stock: 3 });
	const once = await api.insert({ doctype: "Fixed Asset", title: `Прес ${tag}`, asset_group: "machinery", depreciation_method: "once_100", useful_life_months: 1 });
	const late = await api.insert({ doctype: "Fixed Asset", title: `Токарний ${tag}`, asset_group: "machinery", depreciation_method: "straight_line", useful_life_months: 12 });
	await post_acquisition(api, d);
	const head = { operation_kind: "from_inventory", organization: d.org.name, department: d.r.department, warehouse: d.r.warehouse };
	await api.submit({ doctype: "Asset Acquisition", posting_date: d.e.day, ...head, assets: [acquisition_row(d, { asset: once.name, depreciation_method: "once_100", useful_life_months: 1 })] });
	await api.submit({ doctype: "Asset Acquisition", posting_date: p.day, ...head, assets: [acquisition_row(d, { asset: late.name, commissioning_date: p.day })] });
	return { d, a: d.asset, once, late };
}

test("MAY-02 Нарахування амортизації: суми за методами, регістр «Майно», витрати, проводки", async ({ page, desk, api, admin, tag }) => {
	// BUG MAY-02-1: у формі «Нарахування амортизації» немає команди «Заповнити», серверний метод команди недоступний — docs/тестування/дефекти/MAY-02-1.md
	test.fail(true, "BUG MAY-02-1");
	await with_assets(admin, async () => {
		const p = F.period();
		const { d, a, once, late } = await make_three(api, admin, tag);
		// the sums by the methods (docs/майно/нарахування-амортизації.md, А2): straight line (600 − 0) / 12 = 50; 100 % at once = 600
		const expected = [[a.name, "straight_line", 600, 0, 50], [once.name, "once_100", 600, 0, 600]];
		let name;
		await desk.open();
		await test.step("нова форма «Нарахування амортизації»: організація і місяць", async () => {
			await desk.new_doc("Depreciation");
			await set_organization(desk, d.org);
			await desk.show_field("period_month");
			await page.evaluate((v) => cur_frm.set_value("period_month", v), p.from);
			await expect.poll(() => desk.value("period_month"), { message: "місяць нарахування" }).toBe(p.from);
			await desk.model_set({ posting_date: p.to });
		});
		await test.step("команда «Заповнити» (docs/майно/нарахування-амортизації.md:299)", async () => {
			const fill = desk.active().locator(".page-head").getByRole("button", { name: "Заповнити", exact: true }).filter({ visible: true }).first();
			const has_button = await fill.isVisible().catch(() => false);
			if (has_button) {
				await fill.click();
				await desk.idle();
			}
			// BUG MAY-02-1: команди немає; сценарій іде далі — рядки з очікуваними (за docs А1, А2) значеннями вносить користувач
			expect.soft(has_button, "BUG MAY-02-1: у формі є команда «Заповнити»").toBe(true);
			if (!has_button) {
				for (const [asset, method, cost, accumulated, amount] of expected) {
					await desk.model_row("assets", {
						asset, department: d.r.department, depreciation_method: method, cost, accumulated_before: accumulated, residual_before: cost - accumulated, amount,
						income_expense_item: d.item_depreciation, business_line: d.line,
					});
				}
				await drop_empty(desk, "assets", "asset");
			}
			const rows = await page.evaluate(() => JSON.parse(JSON.stringify(cur_frm.doc.assets || [])));
			expect(rows.map((x) => [x.asset, x.depreciation_method, x.cost, x.accumulated_before, x.amount]).sort()).toEqual(expected.sort());
		});
		await test.step("запис і проведення: документ проведено", async () => {
			name = await desk.write();
			await desk.post();
			expect((await api.get_doc("Depreciation", name)).docstatus).toBe(1);
		});
		await test.step("регістр «Майно»: Прихід зносу 50 і 600 (вартість і кількість 0); актив, введений у місяці нарахування, не амортизується", async () => {
			const rows = await api.list("Asset Balance", { filters: { registrar: name }, fields: ["asset", "cost", "depreciation", "qty", "direction"] });
			expect(rows.map((x) => [x.asset, x.cost, x.depreciation, x.qty, x.direction]).sort()).toEqual([[a.name, 0, 50, 0, "receipt"], [once.name, 0, 600, 0, "receipt"]].sort());
			expect(await asset_balance(api, a.name), "знос + вартість після нарахування").toEqual({ cost: 600, depreciation: 50, qty: 1 });
			expect(await asset_balance(api, late.name)).toEqual({ cost: 600, depreciation: 0, qty: 1 });
		});
		await test.step("витрати: «Доходи і витрати» — стаття «Амортизація» 650; управлінська УП-НА-1 (Дт 70 Кт 41); бухгалтерська НА-1 (Дт 92 Кт 131)", async () => {
			const costs = await api.list("Income Expense", { filters: { registrar: name }, fields: ["income_expense_item", "business_line", "expense"] });
			expect(costs).toEqual([{ income_expense_item: d.item_depreciation, business_line: d.line, expense: 650 }]);
			expect(await F.management_entries(api, name)).toEqual([{ dr: "70", cr: "41", amount: 650 }]);
			const ledger = await F.ledger_entries(api, name);
			expect(ledger.every((x) => x.rule === "НА-1" && x.dr === "92" && x.cr === "131"), "НА-1: Дт 92 Кт 131").toBe(true);
			expect(round2(ledger.reduce((s, x) => s + x.amount, 0))).toBe(650);
		});
		await test.step("повторне нарахування за той самий місяць відхиляється", async () => {
			const again = await F.refused(api.submit({ doctype: "Depreciation", posting_date: p.to, period_month: p.from, organization: d.org.name,
				assets: [{ asset: a.name, department: d.r.department, depreciation_method: "straight_line", cost: 600, accumulated_before: 50, residual_before: 550, amount: 50, income_expense_item: d.item_depreciation, business_line: d.line }] }));
			expect(again ?? "(проведено без помилки)", "один документ за місяць й організацію").toMatch(/вже|існує/);
		});
		await test.step("крок «Амортизація» закриття місяця другої організації сам заповнює рядки за А1 і А2: ті самі суми 50 і 600, актив місяця введення не входить", async () => {
			const other = await make_three(api, admin, `${tag}-Б`);
			const closing = await F.close_month(api, other.d.org.name, { lock_after: 0 });
			const step = closing.steps.find((x) => x.step === "depreciation");
			expect(step.step_state, step.message).toBe("done");
			const created = await api.list("Depreciation", { filters: { organization: other.d.org.name, created_by_closing: 1 }, fields: ["name"] });
			expect(created).toHaveLength(1);
			const doc = await api.get_doc("Depreciation", created[0].name);
			expect(doc.docstatus).toBe(1);
			expect(doc.assets.map((x) => [x.asset, x.depreciation_method, x.cost, x.accumulated_before, x.amount]).sort()).toEqual(
				[[other.a.name, "straight_line", 600, 0, 50], [other.once.name, "once_100", 600, 0, 600]].sort()
			);
		});
	});
});

// two assets of an organization accepted before the period and depreciated for the period: straight line 600 / 12 = 50 each
async function make_depreciated(api, admin, tag) {
	const p = F.period();
	const d = await make_assets(api, admin, tag, { stock: 2 });
	const second = await api.insert({ doctype: "Fixed Asset", title: `Прес ${tag}`, asset_group: "machinery", depreciation_method: "straight_line", useful_life_months: 12 });
	const head = { operation_kind: "from_inventory", organization: d.org.name, department: d.r.department, warehouse: d.r.warehouse };
	await post_acquisition(api, d);
	await api.submit({ doctype: "Asset Acquisition", posting_date: d.e.day, ...head, assets: [acquisition_row(d, { asset: second.name })] });
	const row = (asset) => ({ asset, department: d.r.department, depreciation_method: "straight_line", cost: 600, accumulated_before: 0, residual_before: 600, amount: 50, income_expense_item: d.item_depreciation, business_line: d.line });
	const depreciation = await api.submit({ doctype: "Depreciation", posting_date: p.to, period_month: p.from, organization: d.org.name, assets: [row(d.asset.name), row(second.name)] });
	return { d, a: d.asset, b: second, depreciation, p };
}

test("MAY-03 Переміщення, списання, інвентаризація майна", async ({ page, desk, api, admin, tag }) => {
	test.fail(true, "BUG MAY-03-1");
	test.fail(true, "BUG MAY-03-2");
	test.fail(true, "BUG MAY-03-3");
	test.fail(true, "BUG MAY-03-4");
	await with_assets(admin, async () => {
		const { d, a, b, p } = await make_depreciated(api, admin, tag);
		const department_to = await make_department(api, tag);
		let transfer;
		await desk.open();
		await test.step("переміщення: у формі «Переміщення майна» актив переходить до іншого підрозділу", async () => {
			await desk.new_doc("Asset Transfer");
			await set_organization(desk, d.org);
			await desk.show_field("assets");
			await desk.add_row("assets");
			await desk.fill_cell("assets", 1, "asset", a.title, { link: true });
			await desk.fill_cell("assets", 1, "department_to", department_to.title, { link: true });
			await drop_empty(desk, "assets", "asset");
			expect(await desk.row_value("assets", 1, "asset")).toBe(a.name);
			expect(await desk.row_value("assets", 1, "department_to")).toBe(department_to.name);
			transfer = await desk.write();
			await desk.post();
			expect((await api.get_doc("Asset Transfer", transfer)).docstatus).toBe(1);
		});
		await test.step("регістр «Майно»: Видаток із підрозділу-відправника і Прихід у підрозділ-отримувач на ту саму вартість і знос; залишок по підрозділах", async () => {
			const rows = await api.list("Asset Balance", { filters: { registrar: transfer }, fields: ["department", "cost", "depreciation", "qty", "direction"], order_by: "direction asc" });
			const sort = (x) => x.map((r) => [r.direction, r.department, r.cost, r.depreciation, r.qty]).sort();
			expect(sort(rows)).toEqual(sort([
				{ direction: "expense", department: d.r.department, cost: -600, depreciation: -50, qty: -1 },
				{ direction: "receipt", department: department_to.name, cost: 600, depreciation: 50, qty: 1 },
			]));
			expect(await asset_balance(api, a.name, { department: d.r.department }), "відправник").toEqual({ cost: 0, depreciation: 0, qty: 0 });
			expect(await asset_balance(api, a.name, { department: department_to.name }), "отримувач").toEqual({ cost: 600, depreciation: 50, qty: 1 });
			expect(await F.ledger_entries(api, transfer), "переміщення не формує проводок").toEqual([]);
		});
		await test.step("перевірки: переміщення без зміни підрозділу; актив не в підрозділі-відправнику", async () => {
			const row = (values) => ({ asset: a.name, department_to: department_to.name, ...values });
			const same = await F.refused(api.insert({ doctype: "Asset Transfer", organization: d.org.name, assets: [row({ department_from: department_to.name })] }));
			// BUG MAY-03-1: рядок переміщення, де підрозділ і МВО не змінюються, записується без помилки — docs/тестування/дефекти/MAY-03-1.md
			expect.soft(same ?? "(записано без помилки)", "BUG MAY-03-1: «Нічого не змінюється в рядку»").toMatch(/Нічого не змінюється/);
			const wrong = await F.refused(api.submit({ doctype: "Asset Transfer", organization: d.org.name, assets: [row({ asset: a.name, department_from: d.r.department, department_to: d.r.department })] }));
			expect(wrong ?? "(проведено без помилки)", "відправник збігається з регістром").toMatch(/змінилося|Нічого не змінюється|не числиться/);
		});
		let count;
		await test.step("інвентаризація: актив «Верстат» є, «Прес» відсутній (нестача); нестача = залишкова вартість 550; регістрів документ не пише", async () => {
			const rows = [
				{ asset: a.name, department: department_to.name, accounting_qty: 1, actual_qty: 1, deviation_qty: 0, residual_value: 550, deviation_amount: 0 },
				{ asset: b.name, department: d.r.department, accounting_qty: 1, actual_qty: 0, deviation_qty: -1, residual_value: 550, deviation_amount: -550 },
			];
			count = await api.submit({ doctype: "Asset Count", organization: d.org.name, assets: rows });
			// BUG MAY-03-2: «Нестача, всього» (обчислюється за рядками) після запису 0 — docs/тестування/дефекти/MAY-03-2.md
			expect.soft(count.shortage_total, "BUG MAY-03-2: сума нестач = Σ deviation_amount (docs/майно/інвентаризація-майна.md:57)").toBe(550);
			expect(count.surplus_total, "сума лишків").toBe(0);
			expect(await api.list("Asset Balance", { filters: { registrar: count.name } })).toEqual([]);
			expect(await F.ledger_entries(api, count.name)).toEqual([]);
			// BUG MAY-03-3: фактична наявність 2 записується без помилки — docs/тестування/дефекти/MAY-03-3.md
			const two = await F.refused(api.insert({ doctype: "Asset Count", organization: d.org.name, assets: [{ ...rows[0], actual_qty: 2, deviation_qty: 1 }] }));
			expect.soft(two ?? "(записано без помилки)", "BUG MAY-03-3: «Фактична наявність має бути 0 або 1»").toMatch(/0 або 1/);
		});
		let disposal;
		await test.step("списання: на підставі інвентаризації (нестача) створюється «Списання майна» з нестачею; проведення", async () => {
			await desk.open_form("Asset Count", count.name);
			const basis = desk.active().locator(".page-head").getByRole("button", { name: "Створити на підставі", exact: true }).filter({ visible: true }).first();
			const has_basis = await basis.isVisible().catch(() => false);
			// BUG MAY-03-4: у формі «Інвентаризація майна» немає команди «Створити на підставі» (Списання майна, Прийняття до обліку, Переміщення) —
			// docs/тестування/дефекти/MAY-03-4.md; сценарій іде далі: те саме списання створено через API, проводиться у формі
			expect.soft(has_basis, "BUG MAY-03-4: у формі інвентаризації є команда «Створити на підставі»").toBe(true);
			const shortage = await api.exists("Income Expense Item", { predefined_id: "shortage" });
			if (has_basis) {
				await desk.create_on_basis("Списання майна", "Asset Disposal");
				const doc = await desk.doc();
				expect([doc.operation_kind, doc.asset_count], "вид «Нестача при інвентаризації» і підстава — з інвентаризації").toEqual(["shortage", count.name]);
				await desk.model_set({ reason: `Нестача ${tag}`, income_expense_item: doc.income_expense_item || shortage, business_line: doc.business_line || d.line });
				if (!(await desk.rows("assets").count())) await desk.basis_rows();
				disposal = await desk.write();
			} else {
				const draft = await api.insert({
					doctype: "Asset Disposal", operation_kind: "shortage", organization: d.org.name, asset_count: count.name, income_expense_item: shortage, business_line: d.line, reason: `Нестача ${tag}`,
					assets: [{ asset: b.name, department: d.r.department, cost: 600, depreciation_before: 50, final_depreciation: 0, residual_value: 550 }],
				});
				disposal = draft.name;
				await desk.open_form("Asset Disposal", disposal);
			}
			await desk.post();
			expect((await api.get_doc("Asset Disposal", disposal)).docstatus).toBe(1);
		});
		await test.step("регістр «Майно»: Видаток вартості 600 і зносу 50; актив «Вибув»; витрата = залишкова вартість 550", async () => {
			expect(await asset_balance(api, b.name), "актив більше не числиться").toEqual({ cost: 0, depreciation: 0, qty: 0 });
			expect((await api.get_doc("Fixed Asset", b.name)).asset_state).toBe("disposed");
			const costs = await api.list("Income Expense", { filters: { registrar: disposal }, fields: ["income_expense_item", "expense"] });
			expect(round2(costs.reduce((s, x) => s + x.expense, 0))).toBe(550);
		});
		await test.step("проводки: УП-СМ-1 Дт 41 Кт 40 (знос 50), УП-СМ-2 Дт 70 Кт 40 (залишкова 550); СМ-1 Дт 131 Кт рахунок групи НА, СМ-2 Дт 976", async () => {
			expect(await F.management_entries(api, disposal)).toEqual([{ dr: "41", cr: "40", amount: 50 }, { dr: "70", cr: "40", amount: 550 }]);
			const ledger = await F.ledger_entries(api, disposal);
			expect(ledger.map((x) => [x.rule, x.dr, x.amount])).toEqual([["СМ-1", "131", 50], ["СМ-2", "976", 550]]);
			expect(ledger.every((x) => /^1[0-2]\d$/.test(x.cr))).toBe(true);
		});
		await test.step("скасування інвентаризації заборонено, поки є проведене списання на її підставі", async () => {
			const refused = await F.refused(api.call("frappe.client.cancel", { doctype: "Asset Count", name: count.name }));
			// the refusal is the contract (docs/майно/інвентаризація-майна.md:238); the platform words it with its own «Неможливо видалити або скасувати, бо …»
			expect(refused ?? "(скасовано без помилки)", "скасування заборонене, поки є документи на підставі").toMatch(/Спочатку скасуйте|скасувати, бо/);
		});
	});
});

test("MAY-04 Відомість майна: вартість, знос, залишкова вартість за період", async ({ page, desk, api, admin, tag }) => {
	// BUG MAY-04-1: звіт «Відомість майна» не формує рядків — execute повертає лише колонки (docs/майно/звіт-відомість-майна.md) — docs/тестування/дефекти/MAY-04-1.md
	test.fail(true, "BUG MAY-04-1");
	await with_assets(admin, async () => {
		const { d, a, b, p } = await make_depreciated(api, admin, tag);
		const filters = { period_from: d.e.from, period_to: p.to, organization: [d.org.name], asset_state: "in_use", detail: "By Assets" };
		await desk.open();
		await test.step("відомість за період з вересня: по активу — вартість на початок 0, надходження 600, вибуття 0, на кінець 600; знос нараховано 50; залишкова 550; метод і строк", async () => {
			const rows = await S.report(desk, "Asset Register Report", filters);
			for (const asset of [a, b]) {
				const row = rows.find((r) => r.asset === asset.name || r.asset === asset.title);
				expect(row, `рядок активу «${asset.title}»`).toBeTruthy();
				expect([row.cost_opening, row.cost_in, row.cost_out, row.cost_closing]).toEqual([0, 600, 0, 600]);
				expect([row.dep_opening, row.dep_accrued, row.dep_out, row.dep_closing]).toEqual([0, 50, 0, 50]);
				expect([row.residual_opening, row.residual_closing]).toEqual([0, 550]);
				expect(row.method_term).toBe("Прямолінійний, 12 міс.");
			}
		});
		await test.step("правильність: залишкова вартість = вартість − знос; Σ вартості й зносу = сальдо рахунку групи НА і рахунку 131 в ОСВ бухобліку", async () => {
			const rows = (await S.report(desk, "Asset Register Report", filters)).filter((r) => r.cost_closing !== undefined && (r.asset === a.name || r.asset === a.title || r.asset === b.name || r.asset === b.title));
			for (const r of rows) expect(round2(r.cost_closing - r.dep_closing)).toBe(r.residual_closing);
			const osv = await F.run_report(api, "Ledger Trial Balance", { date_from: d.e.from, date_to: p.to, organizations: [d.org.name] });
			const closing = (code, side) => osv.find((r) => r.account_code === code)?.[side] || 0;
			expect(round2(rows.reduce((s, r) => s + r.cost_closing, 0)), "Σ вартості = рахунок групи НА").toBe(closing("104", "closing_dr"));
			expect(round2(rows.reduce((s, r) => s + r.dep_closing, 0)), "Σ зносу = рахунок 131").toBe(closing("131", "closing_cr"));
		});
	});
});
