// Розділ 15 «Адміністрування і права» docs/тестування/сценарії-e2e.md (ADM-01…ADM-07).
// Очікування — з docs/адміністрування (профілі-доступу.md, групи-доступу.md, журнал-змін.md, журнал-реєстрації.md,
// групове-перепроведення.md, видалення-позначених.md, заміна-дублів-контрагентів.md, завантаження-з-файлу.md,
// перевірка-регістрів.md). Дані — через API з унікальним tag; профілі, групи й користувачі — окремі для кожного запуску.
const { test, expect } = require("../lib/fixtures");
const { refs, make_counterparty, make_supplier, make_contract, make_item, make_organization, post_purchase_receipt, goods_row, moves, today } = require("../lib/data");
const A = require("../lib/adm");
const S = require("../lib/sales");

const ADMIN_ROLE_CALL = (page, name, args) => page.evaluate(([n, a]) => frappe.xcall(n, a), [name, args]);

test.describe("ADM-01", () => {
test.use({ logged_in: false, ignore_console: [/not permitted|Недостатньо|permission|403/i] });

test("ADM-01 Профілі й групи доступу: менеджер не бачить зарплату й чужих контрагентів, бухгалтер не змінює ціни", async ({ page, desk, admin, tag }) => {
	const mgr = `mgr-${tag}@hivefirm.test`.toLowerCase();
	const acc = `acc-${tag}@hivefirm.test`.toLowerCase();

	await test.step("постачувані профілі «Менеджер з продажу» і «Бухгалтер-обліковець» є (профілі-доступу.md: предвизначені елементи)", async () => {
		// BUG ADM-01-2: на сайті немає постачуваних профілів — docs/тестування/дефекти/ADM-01-2.md
		test.fail(true, "BUG ADM-01-2");
		const supplied = (await admin.list("Access Profile", { filters: { is_supplied: 1 }, fields: ["profile_name", "supplied_id"] })).map((p) => p.supplied_id);
		expect.soft(supplied, "постачувані профілі").toEqual(expect.arrayContaining(["sales_manager", "accountant"]));
	});

	// власні профілі з ролями постачуваних і види доступу «Групи контрагентів»
	const p_mgr = await admin.insert({ doctype: "Access Profile", profile_name: `Менеджер ${tag}`, roles: [{ role: "Менеджер з продажу" }], access_kinds: [{ access_kind: "counterparty_group", all_allowed: 0 }] });
	const p_acc = await admin.insert({ doctype: "Access Profile", profile_name: `Бухгалтер ${tag}`, roles: [{ role: "Бухгалтер-обліковець" }] });
	const cag_own = await admin.insert({ doctype: "Counterparty Access Group", access_group_name: `Свої ${tag}` });
	const cag_other = await admin.insert({ doctype: "Counterparty Access Group", access_group_name: `Чужі ${tag}` });
	await A.make_user(admin, mgr);
	await A.make_user(admin, acc);
	await admin.insert({ doctype: "Access Group", group_name: `Менеджери ${tag}`, profile: p_mgr.name, users: [{ user: mgr }], counterparty_groups: [{ counterparty_access_group: cag_own.name }] });
	await admin.insert({ doctype: "Access Group", group_name: `Бухгалтери ${tag}`, profile: p_acc.name, users: [{ user: acc }] });

	await test.step("запис групи видає користувачам ролі профілю й обмеження за групами контрагентів (групи-доступу.md: синхронізація прав)", async () => {
		// BUG ADM-01-1: запис групи доступу не змінює ролі й обмеження користувача — docs/тестування/дефекти/ADM-01-1.md
		test.fail(true, "BUG ADM-01-1");
		expect.soft(await A.roles_of(admin, mgr), "ролі менеджера від групи").toContain("Менеджер з продажу");
		expect.soft(await A.roles_of(admin, acc), "ролі бухгалтера від групи").toContain("Бухгалтер-обліковець");
		const perms = await admin.list("User Permission", { filters: { user: mgr, allow: "Counterparty Access Group" }, fields: ["for_value"] });
		expect.soft(perms.map((p) => p.for_value), "обмеження менеджера за групами контрагентів").toEqual([cag_own.name]);
	});

	// далі перевіряються самі права; якщо група їх не видала (дефект вище), їх виставляє те, що мала б виставити синхронізація
	const m_api = await A.make_user(admin, mgr, ["Менеджер з продажу"]);
	const a_api = await A.make_user(admin, acc, ["Бухгалтер-обліковець"]);
	if (!(await admin.exists("User Permission", { user: mgr, allow: "Counterparty Access Group", for_value: cag_own.name }))) {
		await admin.insert({ doctype: "User Permission", user: mgr, allow: "Counterparty Access Group", for_value: cag_own.name, apply_to_all_doctypes: 1 });
	}
	const own = await make_counterparty(admin, `${tag}-own`, { access_group: cag_own.name });
	const other = await make_counterparty(admin, `${tag}-other`, { access_group: cag_other.name });

	await test.step("менеджер у браузері: список контрагентів — лише своя група, чужого контрагента форма не відкриває", async () => {
		await A.login_as(page, mgr);
		await desk.open();
		await desk.open_list("Counterparty");
		await desk.list_filter("counterparty_name", tag);
		const names = await desk.list_rows().allInnerTexts();
		expect(names.join("\n"), "свій контрагент у списку").toContain(own.counterparty_name);
		expect(names.join("\n"), "чужого контрагента немає в списку").not.toContain(other.counterparty_name);
		const res = await A.attempt(() => m_api.get_doc("Counterparty", other.name));
		expect(res.ok, "чужого контрагента сервер не віддає").toBeFalsy();
		expect(res.status).toBe(403);
	});

	await test.step("менеджер не бачить зарплату: документи «Нарахування зарплати» і «Відомість» недоступні, у меню розділу немає зарплати", async () => {
		for (const dt of ["Payroll Accrual", "Payroll Statement", "Employee"]) {
			const res = await A.attempt(() => m_api.list(dt, { limit: 1 }));
			expect(res.ok, `список ${dt} менеджеру недоступний`).toBeFalsy();
			expect(res.status).toBe(403);
		}
		const sections = (await desk.sections()).map((s) => s.id);
		expect(sections, "розділ зарплати відсутній у меню менеджера").not.toContain("payroll");
		const cmds = (await desk.sections()).flatMap((s) => s.commands.map((c) => `${c.target}`));
		expect(cmds.filter((c) => /Payroll|Employee/.test(c)), "команди зарплати в меню менеджера").toEqual([]);
	});

	await test.step("бухгалтер у браузері: ціни не змінює — «Встановлення цін» не створити, не записати", async () => {
		await A.login_as(page, acc);
		await desk.open();
		const res = await A.attempt(() => a_api.insert({ doctype: "Price Setting", price_type: "x" }));
		expect(res.ok, "створення «Встановлення цін» бухгалтером відхилено").toBeFalsy();
		expect(res.status).toBe(403);
		const can = await page.evaluate(() => ["create", "write", "submit"].filter((p) => frappe.perm.has_perm("Price Setting", 0, p)));
		expect(can, "права бухгалтера на «Встановлення цін» в інтерфейсі").toEqual([]);
		const price_types = await A.attempt(() => a_api.insert({ doctype: "Price Type", title: `Тип ${tag}` }));
		expect(price_types.ok, "вид цін бухгалтер теж не створює").toBeFalsy();
	});
});
});

test.describe("ADM-02", () => {
// відкриття зламаних сторінок журналів друкує помилки сервера в консоль — це й є дефект сценарію
test.use({ ignore_console: [/ChangeLogView|activity_log_report|has no attribute/] });

test("ADM-02 Журнал змін і журнал реєстрації: хто, коли і що змінив; входи й помилки входу", async ({ page, desk, api, admin, tag }) => {
	const { Api } = require("../lib/api");
	const { ENV } = require("../lib/env");
	const cp = await make_counterparty(api, tag);
	await api.update("Counterparty", cp.name, { counterparty_name: `Контрагент ${tag} (нова назва)`, comment: `Зміна ${tag}` });

	await test.step("журнал змін об'єкта: створення і зміна, у зміні — поля з було/стало (журнал-змін.md: структура результату)", async () => {
		const history = await admin.call("frappe.beeone.change_log.get_history", { doctype: "Counterparty", name: cp.name });
		expect(history.map((h) => h.action), "від найновішої зміни до найстарішої").toEqual(["Update", "Create"]);
		expect(history.every((h) => h.user === "e2e@hivefirm.test"), "користувач, що зробив зміну").toBeTruthy();
		const rows = Object.fromEntries(history[0].rows.map((r) => [r.field, r]));
		expect(rows.counterparty_name.old_value).toBe(`Контрагент ${tag}`);
		expect(rows.counterparty_name.new_value).toBe(`Контрагент ${tag} (нова назва)`);
		expect(rows.comment.new_value).toBe(`Зміна ${tag}`);
		const log = await admin.call("frappe.beeone.change_log.get_log", { doctype: "Counterparty", user: "e2e@hivefirm.test", action: "Update", limit: 50 });
		expect(log.map((l) => l.ref_name), "журнал за відбором: вид, користувач, дія").toContain(cp.name);
		expect(log.every((l) => l.action === "Update" && l.ref_doctype === "Counterparty")).toBeTruthy();
	});

	await test.step("команда «Історія змін» у формі контрагента (журнал-змін.md:16)", async () => {
		// BUG ADM-02-1: у формі об'єкта немає команди «Історія змін» — docs/тестування/дефекти/ADM-02-1.md
		test.fail(true, "BUG ADM-02-1");
		await desk.open();
		await desk.open_form("Counterparty", cp.name);
		const items = await page.evaluate(() => [...document.querySelectorAll(".bo-win.is-active .dropdown-menu li, .bo-win.is-active .page-actions button")].map((e) => e.innerText.trim()));
		expect.soft(items.join("|"), "команда форми «Історія змін»").toContain("Історія змін");
	});

	await test.step("журнал за всіма об'єктами з розділу «Адміністрування»: запис про зміну контрагента видно на екрані (журнал-змін.md:17)", async () => {
		// BUG ADM-02-2: сторінка «Журнал змін» не відкривається — сервер падає на get_list — docs/тестування/дефекти/ADM-02-2.md
		test.fail(true, "BUG ADM-02-2");
		await desk.menu("settings", "Журнал змін");
		await expect.soft(desk.active().locator(".frappe-list"), "журнал показує запис про зміну").toContainText(cp.name, { timeout: 8000 });
	});

	await test.step("журнал змін ведеться для документів і довідників з переліку docs: накладна, номенклатура, група доступу (журнал-змін.md:25-29)", async () => {
		// BUG ADM-02-4: журнал змін не ведеться для «Прибуткової накладної», «Номенклатури», «Групи доступу» — docs/тестування/дефекти/ADM-02-4.md
		test.fail(true, "BUG ADM-02-4");
		const { make_supplier, make_item, post_purchase_receipt } = require("../lib/data");
		const sup = await make_supplier(api, tag);
		const item = await make_item(api, tag);
		await api.update("Item", item.name, { item_name: `Товар ${tag} (нова назва)` });
		const pr = await post_purchase_receipt(api, tag, sup, [{ item: item.name, qty: 1, price: 10 }]);
		const group = await admin.insert({ doctype: "Access Group", group_name: `Група ${tag}`, profile: (await admin.insert({ doctype: "Access Profile", profile_name: `Профіль ${tag}`, roles: [{ role: "Комірник" }] })).name });
		for (const [dt, name] of [["Purchase Receipt", pr.name], ["Item", item.name], ["Access Group", group.name]]) {
			const h = await admin.call("frappe.beeone.change_log.get_history", { doctype: dt, name });
			expect.soft(h.length, `історія змін ${dt} ${name}`).toBeGreaterThan(0);
		}
	});

	await test.step("журнал реєстрації: вхід користувача записано, помилка входу — зі статусом «Failed» (журнал-реєстрації.md: що пишеться)", async () => {
		const bad = await new Api(ENV.url).login(ENV.user, "Wrong-Pass-1").then(() => null, (e) => e);
		expect(bad, "вхід з хибним паролем відхилено").toBeTruthy();
		const entries = await admin.list("Activity Log", { filters: { user: ENV.user, operation: "Login" }, fields: ["status", "subject"], order_by: "creation desc", limit: 20 });
		expect(entries.map((e) => e.status), "успішний вхід записано").toContain("Success");
		expect(entries.map((e) => e.status), "помилку входу записано").toContain("Failed");
	});

	await test.step("звіт «Журнал дій користувачів» (Адміністрування): події входу за сьогодні (журнал-реєстрації.md: колонки, відбори)", async () => {
		// BUG ADM-02-3: звіт «Журнал дій користувачів» не формується — у модуля звіту немає execute — docs/тестування/дефекти/ADM-02-3.md
		test.fail(true, "BUG ADM-02-3");
		await desk.open_route(["query-report", "Activity Log Report"]);
		await page.waitForTimeout(4000);
		const rows = await page.evaluate(() => (window.frappe && frappe.query_report && frappe.query_report.data) || []);
		expect.soft(rows.length, "звіт показує події входу за сьогодні").toBeGreaterThan(0);
	});
});
});

// ---------------------------------------------------------------- ADM-03

// the page «Групове перепроведення»: the kinds of documents, the period, the organization, the scope, the action on error; then the run
async function reposting_run(page, desk, { org, scope, on_error, types }) {
	const win = desk.active();
	const params = { period_from: today(), period_to: today(), organization: org, scope, on_error };
	await page.evaluate((p) => Object.entries(p).forEach(([k, v]) => hivefirm.batch_reposting.page.controls[k].set_value(v)), params);
	await win.locator(".hf-br-links a[data-act=none]").click();
	for (const t of types) {
		await win.locator(".hf-br-search").fill(t);
		await win.locator(".hf-br-links a[data-act=all]").click();
	}
	await win.locator(".hf-br-search").fill("");
	await win.locator(".hf-br-count").click();
	const count_text = win.locator(".hf-br-count-text");
	await expect(count_text).toContainText("Буде перепроведено");
	const count = +(await count_text.locator("b").innerText());
	await win.locator(".hf-br-start").click();
	await page.locator(".modal.show").getByRole("button", { name: "Так", exact: true }).click();
	const result = win.locator(".hf-br-result");
	await expect(result).toContainText("Оброблено", { timeout: 90000 });
	await S.close_messages(page); // сервер показує й повідомлення про помилки окремих документів
	const m = (await result.locator(".hf-br-summary").innerText()).match(/Оброблено (\d+), проведено (\d+), помилок (\d+)/);
	const errors = await result.locator(".hf-br-errors tbody tr").evaluateAll((rows) => rows.map((r) => [...r.children].map((c) => c.innerText.trim())));
	return { count, processed: +m[1], posted: +m[2], failed: +m[3], errors };
}

test.describe("ADM-03", () => {
test.use({ ignore_console: [/Не вибрано жодного/] });

test("ADM-03 Групове перепроведення: рахунок, перепроведення за період, непроведені, помилка й «Зупинитися»", async ({ page, desk, api, admin, tag }) => {
	const r = await refs(api);
	const org = await make_organization(admin, tag);
	const sup = await make_supplier(api, tag);
	const contract = await make_contract(api, sup.counterparty.name, org.name, { contract_kind: "with_supplier" });
	const item = await make_item(api, tag);
	const values = { organization: org.name, contract: contract.name };
	const pr1 = await post_purchase_receipt(api, `${tag}-1`, sup, [{ item: item.name, qty: 10, price: 10 }], values);
	const pr2 = await post_purchase_receipt(api, `${tag}-2`, sup, [{ item: item.name, qty: 5, price: 20 }], values);
	const draft = (suffix, rows) =>
		api.insert({
			doctype: "Purchase Receipt", operation_kind: "from_supplier", organization: org.name, counterparty: sup.counterparty.name, contract: contract.name, supplier_number: `ПН-${tag}-${suffix}`,
			supplier_date: today(), warehouse: r.warehouse, department: r.department, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable", inventory: rows,
		});
	const bad = await draft("E", []); // збережений без проведення і не проводиться: порожня таблична частина
	const good = await draft("G", [goods_row(r, item.name, 2, 30)]);
	const before = async (doc) => (await moves(api, "Stock", doc.name, ["item", "qty", "amount"]));
	const stock_before = [await before(pr1), await before(pr2)];
	const BAD_MSG = "Не заповнено список „Запаси“";

	await desk.open();
	await desk.menu("settings", "Групове перепроведення");
	const win = desk.active();
	await expect(win.locator(".hf-br-type-list label").first()).toBeVisible();

	await test.step("параметри за замовчуванням: період — сьогодні, «Проведені», «Пропустити і продовжити», відновлення послідовностей (групове-перепроведення.md: параметри)", async () => {
		const v = await page.evaluate(() => hivefirm.batch_reposting.page.values());
		expect(v.scope).toBe("posted");
		expect(v.on_error).toBe("continue");
		expect(v.restore_sequences).toBe(1);
		expect(v.period_to).toBe(today());
		expect(v.period_from, "початок поточного місяця").toBe(today().slice(0, 8) + "01");
	});

	await test.step("жодного виду документів: запуск відхилено «Не вибрано жодного виду документів»", async () => {
		await win.locator(".hf-br-links a[data-act=none]").click();
		await win.locator(".hf-br-count").click();
		await expect(page.locator(".msgprint, .modal.show").filter({ hasText: "Не вибрано жодного виду документів" }).first()).toBeVisible();
		await S.close_messages(page);
	});

	await test.step("«Проведені»: рахунок = 2, перепроведено 2 без помилок; рухи й проведення документів не змінились", async () => {
		const res = await reposting_run(page, desk, { org: org.name, scope: "posted", on_error: "continue", types: ["Purchase Receipt"] });
		expect(res).toMatchObject({ count: 2, processed: 2, posted: 2, failed: 0, errors: [] });
		expect([await before(pr1), await before(pr2)], "рухи «Запаси» ті самі").toEqual(stock_before);
		expect((await api.get_doc("Purchase Receipt", pr1.name)).docstatus).toBe(1);
		expect((await api.get_doc("Purchase Receipt", bad.name)).docstatus, "непроведені не чіпає").toBe(0);
		expect((await api.get_doc("Purchase Receipt", good.name)).docstatus).toBe(0);
	});

	await test.step("«Проведені і непроведені», «Зупинитися»: зупинка на першому, що не проводиться; решта непроведених лишається", async () => {
		const res = await reposting_run(page, desk, { org: org.name, scope: "all", on_error: "stop", types: ["Purchase Receipt"] });
		expect(res.count).toBe(4);
		expect(res).toMatchObject({ processed: 3, posted: 2, failed: 1 });
		expect(res.errors[0].join(" "), "таблиця помилок: документ і повідомлення").toContain(bad.name);
		expect(res.errors[0].join(" ")).toContain(BAD_MSG);
		expect((await api.get_doc("Purchase Receipt", good.name)).docstatus, "після зупинки не проведено").toBe(0);
	});

	await test.step("«Проведені і непроведені», «Пропустити і продовжити»: проводиться придатний, помилковий — у таблиці помилок", async () => {
		const res = await reposting_run(page, desk, { org: org.name, scope: "all", on_error: "continue", types: ["Purchase Receipt"] });
		expect(res).toMatchObject({ count: 4, processed: 4, posted: 3, failed: 1 });
		expect(res.errors[0].join(" ")).toContain(bad.name);
		expect(res.errors[0].join(" ")).toContain(BAD_MSG);
		expect((await api.get_doc("Purchase Receipt", good.name)).docstatus, "непроведений проведено").toBe(1);
		expect(await before(good), "рухи нового проведення").toEqual([{ item: item.name, qty: 2, amount: 60 }]);
		expect((await api.get_doc("Purchase Receipt", bad.name)).docstatus, "помилковий лишився непроведеним").toBe(0);
		expect([await before(pr1), await before(pr2)], "рухи перепроведених ті самі").toEqual(stock_before);
	});

	await test.step("у журналі змін для проведеного документа — запис «Проведення» (групове-перепроведення.md: що створює і змінює)", async () => {
		// BUG ADM-03-2: журнал змін не ведеться для «Прибуткової накладної» — docs/тестування/дефекти/ADM-03-2.md
		test.fail(true, "BUG ADM-03-2");
		const history = await admin.call("frappe.beeone.change_log.get_history", { doctype: "Purchase Receipt", name: good.name });
		expect.soft(history.map((h) => h.action)).toContain("Submit");
	});

	await test.step("запуск і результат обробки — у журналі реєстрації (групове-перепроведення.md, алгоритм, п. 7)", async () => {
		// BUG ADM-03-1: групове перепроведення не пише початок і результат у журнал реєстрації — docs/тестування/дефекти/ADM-03-1.md
		test.fail(true, "BUG ADM-03-1");
		const log = await admin.list("Activity Log", { filters: { user: "e2e@hivefirm.test" }, fields: ["subject", "content"], order_by: "creation desc", limit: 30 });
		expect.soft(log.filter((l) => /перепровед|repost/i.test(`${l.subject} ${l.content}`)).length, "записи журналу реєстрації про обробку").toBeGreaterThanOrEqual(1);
	});
});
});

// ---------------------------------------------------------------- ADM-04

const DEL = "hivefirm.administration.page.delete_marked_items.delete_marked_items.";

test.describe("ADM-04", () => {
test.use({ ignore_console: [/not permitted|Недостатньо|Немає прав|403/i] });

test("ADM-04 Видалення позначених: позначені без посилань видаляються, з посиланням від непозначених — ні", async ({ page, desk, api, admin, tag }) => {
	const S2 = require("../lib/sales");
	const r = await refs(api);
	const mark = (dt, name) => admin.update(dt, name, { deletion_mark: 1 });
	const alone = await make_counterparty(api, `${tag}-A`); // позначений, посилань немає
	const used = await make_counterparty(api, `${tag}-B`); // позначений, але на нього посилається непозначений договір
	const used_contract = await make_contract(api, used.name, r.organization);
	const pair = await make_counterparty(api, `${tag}-C`); // позначений разом зі своїм договором: посилання від позначеного не блокує
	const pair_contract = await make_contract(api, pair.name, r.organization);
	for (const [dt, name] of [["Counterparty", alone.name], ["Counterparty", used.name], ["Counterparty", pair.name], ["Counterparty Contract", pair_contract.name]]) await mark(dt, name);
	const exists = (dt, name) => admin.exists(dt, { name });

	await test.step("користувач позначає контрагента командою «Позначити на видалення» у формі (видалення-позначених.md: позначка на видалення)", async () => {
		// BUG ADM-04-1: у формі контрагента немає команди «Позначити на видалення» — docs/тестування/дефекти/ADM-04-1.md
		test.fail(true, "BUG ADM-04-1");
		await desk.open();
		await desk.open_form("Counterparty", alone.name);
		const items = await page.evaluate(() => [...document.querySelectorAll(".bo-win.is-active .dropdown-menu li, .bo-win.is-active .page-actions button")].map((e) => e.innerText.trim()));
		expect.soft(items.join("|"), "команда форми «Позначити на видалення»").toContain("Позначити на видалення");
	});

	await test.step("обробка «Видалення позначених» є в розділі «Адміністрування» (видалення-позначених.md:15, 156)", async () => {
		// BUG ADM-04-2: обробки немає в меню й сторінка без інтерфейсу — docs/тестування/дефекти/ADM-04-2.md
		test.fail(true, "BUG ADM-04-2");
		const labels = (await desk.sections()).flatMap((s) => s.commands.map((c) => c.label));
		expect.soft(labels.filter((l) => /Видалення позначених/.test(l)), "команда меню обробки").not.toEqual([]);
	});

	await test.step("пошук позначених: у кожного — кількість блокуючих посилань; з посиланням від непозначеного — не можна видаляти", async () => {
		const found = await admin.call(DEL + "get_marked_items", { object_types: JSON.stringify(["Counterparty", "Counterparty Contract"]) });
		const by = Object.fromEntries(found.map((f) => [f.object_name, f]));
		expect(by[alone.name]).toMatchObject({ blocking_refs: 0, delete_flag: 1 });
		expect(by[used.name].blocking_refs).toBe(1);
		expect(by[used.name].delete_flag).toBe(0);
		expect(by[pair.name], "посилання від позначеного договору не блокує").toMatchObject({ blocking_refs: 0, delete_flag: 1 });
	});

	const result = await admin.call(DEL + "delete_marked_items", { mode: "all", object_types: JSON.stringify(["Counterparty", "Counterparty Contract"]) });

	await test.step("видалено позначений без посилань; контрагент з посиланням від непозначеного договору лишився разом з договором", async () => {
		expect(await exists("Counterparty", alone.name), "позначений без посилань видалено").toBeNull();
		expect(await exists("Counterparty", used.name), "контрагент з посиланням від непозначеного договору лишився").toBeTruthy();
		expect(await exists("Counterparty Contract", used_contract.name), "договір, що посилається, не чіпали").toBeTruthy();
	});

	await test.step("позначений контрагент разом з позначеним договором видаляються разом: договір раніше за контрагента (видалення-позначених.md:160, 162)", async () => {
		// BUG ADM-04-5: пара «контрагент + його договір», обидва позначені, не видаляється (в результаті — «Неможливо видалити через блокуючі або циклічні посилання») — docs/тестування/дефекти/ADM-04-5.md
		test.fail(true, "BUG ADM-04-5");
		expect.soft(await exists("Counterparty Contract", pair_contract.name), "договір пари видалено").toBeNull();
		expect.soft(await exists("Counterparty", pair.name), "контрагента пари видалено").toBeNull();
		expect.soft(result.deleted.map((d) => d.object_name)).toEqual(expect.arrayContaining([alone.name, pair.name, pair_contract.name]));
	});

	await test.step("результат: таблиця «Не вдалося видалити» з причиною посилання для заблокованого (видалення-позначених.md, алгоритм, п. 6)", async () => {
		// BUG ADM-04-3: заблокований посиланням об'єкт не потрапляє в таблицю «Не вдалося видалити» в режимі «Автоматично всі позначені» — docs/тестування/дефекти/ADM-04-3.md
		test.fail(true, "BUG ADM-04-3");
		expect.soft(result.failed.map((f) => f.object_name), "таблиця «Не вдалося видалити»").toContain(used.name);
	});

	await test.step("видалені лежать у «Deleted Document», у журналі змін — запис «Видалення» (видалення-позначених.md, п. 7)", async () => {
		const deleted = await admin.list("Deleted Document", { filters: { deleted_doctype: "Counterparty", deleted_name: alone.name }, fields: ["name"] });
		expect(deleted.length, "запис «Deleted Document» (відновлення можливе)").toBe(1);
		const history = await admin.call("frappe.beeone.change_log.get_history", { doctype: "Counterparty", name: alone.name });
		expect(history.map((h) => h.action), "журнал змін: видалення").toContain("Delete");
	});

	await test.step("права: користувач без ролі «Видалення позначених об'єктів» (менеджер з продажу) обробку не запускає", async () => {
		const mgr = await S2.user_with_roles(admin, `adm04-${tag}@hivefirm.test`.toLowerCase(), ["Менеджер з продажу"]);
		const res = await A.attempt(() => mgr.call(DEL + "delete_marked_items", { mode: "all" }));
		expect(res.ok, "запуск відхилено").toBeFalsy();
		expect(res.status).toBe(403);
		expect(await exists("Counterparty", used.name), "нічого не видалено").toBeTruthy();
	});

	await test.step("початок і результат обробки — у журналі реєстрації (видалення-позначених.md, п. 7)", async () => {
		// BUG ADM-04-4: обробка не пише в журнал реєстрації — docs/тестування/дефекти/ADM-04-4.md
		test.fail(true, "BUG ADM-04-4");
		const log = await admin.list("Activity Log", { fields: ["subject", "content"], order_by: "creation desc", limit: 30 });
		expect.soft(log.filter((l) => /видален|delete/i.test(`${l.subject} ${l.content}`) && !/logged|вийшов/i.test(l.subject)).length, "записи про обробку").toBeGreaterThanOrEqual(2);
	});

	// те, що лишилося позначеним, не заважає наступним запускам обробки на цьому сайті
	for (const [dt, name] of [["Counterparty Contract", used_contract.name], ["Counterparty", used.name], ["Counterparty Contract", pair_contract.name], ["Counterparty", pair.name]]) await admin.delete(dt, name).catch(() => {});
});
});
