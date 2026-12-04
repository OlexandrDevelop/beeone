// Розділ 11 «Зарплата і кадри» docs/тестування/сценарії-e2e.md (ZAR-01…ZAR-06).
// Очікування — з docs/зарплата (фізичні-особи.md, співробітники.md, кадрове-переміщення.md, кадрові-дані.md, табель.md,
// нарахування-зарплати.md, платіжна-відомість.md, регістр-розрахунки-з-персоналом.md, звіт-розрахунковий-листок.md,
// звіт-зведення-нарахувань.md). Дані — через API з унікальним tag; основну дію сценарію користувач робить у формі.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs } = require("../lib/data");
const Z = require("../lib/zar");
const S = require("../lib/sales");

// the accounting of the payroll is an option of the accounting settings: the scenarios of the section need it on
test.beforeEach(async ({ admin }) => {
	await S.set_settings(admin, { use_payroll: 1 });
});

test("ZAR-01 Фізособа і співробітник, прийом на роботу", async ({ page, desk, api, tag }) => {
	// BUG ZAR-01-1: форма не виконує «При зміні» (РНОКПП не заповнює дату народження і стать) — docs/тестування/дефекти/ZAR-01-1.md
	const r = await refs(api);
	const dep = await Z.make_department(api, tag);
	const position = await Z.make_position(api, tag);
	const schedule = await Z.make_schedule(api, tag);
	const last = `Тест${Z.letters(tag)}`;
	const birth = "1990-05-15";
	const tax_id = Z.make_tax_id(birth, "male");

	await desk.open();
	let individual;
	await test.step("фізична особа: РНОКПП заповнює дату народження і стать, ПІБ складається автоматично", async () => {
		await desk.new_doc("Individual");
		await desk.fill("tax_id", tax_id);
		// РНОКПП: перші 5 цифр — дні від 31.12.1899, передостання цифра непарна — чоловіча (фізичні-особи.md, «РНОКПП»)
		await desk.change("tax_id", null, async () => (await desk.value("birth_date")) === birth && (await desk.value("gender")) === "male");
		expect.soft(desk.missed, "BUG ZAR-01-1: форма особи не виконала «При зміні» РНОКПП").toEqual([]);
		expect.soft(await desk.value("birth_date"), "BUG ZAR-01-1: дата народження з РНОКПП").toBe(birth);
		expect.soft(await desk.value("gender"), "BUG ZAR-01-1: стать з РНОКПП").toBe("male");
		// далі сценарій іде з вручну введеними значеннями
		if (!(await desk.value("birth_date"))) await desk.model_set({ birth_date: birth });
		if (!(await desk.value("gender"))) await desk.select("gender", "Чоловіча");
		await desk.fill("last_name", last);
		await desk.fill("first_name", "Петро");
		await desk.fill("middle_name", "Олексійович");
		await desk.save_and_close();
		const doc = await api.get_doc("Individual", await api.exists("Individual", { tax_id }));
		individual = doc.name;
		expect(doc.full_name, "ПІБ = Прізвище Ім'я По батькові").toBe(`${last} Петро Олексійович`);
		expect(doc.code, "код — 9 знаків, присвоєно при записі").toMatch(/^\d{9}$|^.{1,9}$/);
	});

	let employee;
	await test.step("співробітник: табельний номер присвоєно, стан «Не прийнято» до прийому", async () => {
		await desk.new_doc("Employee");
		await desk.fill_link("individual", last);
		if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
		// табельний номер присвоює сервер при першому записі (співробітники.md, «Табельний номер»): поле не обов'язкове для користувача
		// BUG ZAR-01-2: поле «Табельний номер» обов'язкове в формі, запис без нього заблоковано — docs/тестування/дефекти/ZAR-01-2.md
		const required = await page.evaluate(() => !!cur_frm.fields_dict.employee_number.df.reqd);
		expect.soft(required, "BUG ZAR-01-2: «Табельний номер» не має бути обов'язковим у формі").toBe(false);
		if (required) await desk.model_set({ employee_number: tag.slice(-9) });
		await desk.save_and_close();
		const doc = await api.get_doc("Employee", await api.exists("Employee", { individual }));
		employee = doc.name;
		expect(doc.individual).toBe(individual);
		expect(doc.state, "до прийому стан «Не прийнято»").toBe("not_hired");
		expect(doc.employment_type, "тип зайнятості за замовчуванням — основне місце").toBe("main");
		expect(doc.payout_method, "спосіб виплати за замовчуванням — через касу").toBe("cash");
	});

	let hire_name;
	await test.step("кадровий документ «Прийом»: проведення записує кадрові дані й оновлює картку співробітника", async () => {
		await desk.new_doc("Hire Transfer Dismissal");
		expect(await desk.value("operation_kind"), "вид операції за замовчуванням — «Прийом»").toBe("hire");
		if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
		await desk.add_row("employees");
		await desk.fill_cell("employees", 1, "employee", last, { link: true });
		// для прийому тип зайнятості — з картки співробітника (кадрове-переміщення.md, «Співробітник»)
		await desk.change("employee", 1, async () => (await desk.row_value("employees", 1, "employment_type")) === "main");
		expect.soft(desk.missed.filter((x) => x.startsWith("employee")), "BUG ZAR-01-3: форма не підставила тип зайнятості з картки співробітника").toEqual([]);
		await desk.model_set({ effective_date: "2026-02-01", employment_type: "main" }, "employees", 1);
		await desk.fill_cell("employees", 1, "department", dep.title, { link: true });
		await desk.fill_cell("employees", 1, "position", position.title, { link: true });
		await desk.model_set({ work_schedule: schedule.name }, "employees", 1);
		await desk.write();
		await desk.post();
		hire_name = (await desk.doc()).name;
	});

	await test.step("після проведення: стан «Працює», дата прийому, підрозділ і посада з кадрових даних", async () => {
		const e = await api.get_doc("Employee", employee);
		expect(e.state).toBe("working");
		expect(e.hire_date).toBe("2026-02-01");
		expect(e.department).toBe(dep.name);
		expect(e.position).toBe(position.name);
		const history = await api.list("Employee History", { filters: { employee }, fields: ["period", "is_working", "department", "position", "basis_document"] });
		expect(history, "один запис кадрових даних «працює» з дати набрання чинності").toHaveLength(1);
		expect(history[0]).toMatchObject({ period: "2026-02-01", is_working: 1, department: dep.name, position: position.name, basis_document: hire_name });
	});

	await test.step("табельний номер без введення присвоюється при першому записі", async () => {
		const other = await Z.make_employee(api, `${tag}4`);
		expect(other.employee_number).toBeTruthy();
	});

	await test.step("перевірки: друге основне місце роботи, повторний РНОКПП, вік до 14 років", async () => {
		await expect(api.insert({ doctype: "Employee", individual, organization: r.organization, employment_type: "main", payout_method: "cash" })).rejects.toThrow(/Основне місце роботи фізичної особи в організації вже оформлено/);
		await expect(Z.make_individual(api, `${tag}2`, { tax_id })).rejects.toThrow(/РНОКПП .* належить фізичній особі/);
		await expect(Z.make_individual(api, `${tag}3`, { birth_date: "2020-01-01", tax_id: Z.make_tax_id("2020-01-01") })).rejects.toThrow(/Вік особи менший за 14 років/);
	});
});

test("ZAR-02 Кадрове переміщення, звільнення", async ({ page, desk, api, tag }) => {
	const r = await refs(api);
	const staff = await Z.make_staff(api, tag, { salary: 0 });
	const e = staff.employee;
	const last = `Тест${Z.letters(tag)}`;
	const dep2 = await Z.make_department(api, `${tag}B`);
	const pos2 = await Z.make_position(api, `${tag}B`);
	const schedule = await Z.make_schedule(api, `${tag}B`);

	await desk.open();
	await test.step("переведення в інший підрозділ і на іншу посаду: нові кадрові дані з дати набрання чинності", async () => {
		await desk.new_doc("Hire Transfer Dismissal");
		await desk.select("operation_kind", "Переведення");
		if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
		await desk.add_row("employees");
		await desk.fill_cell("employees", 1, "employee", last, { link: true });
		await desk.fill_cell("employees", 1, "department", dep2.title, { link: true });
		await desk.fill_cell("employees", 1, "position", pos2.title, { link: true });
		await desk.model_set({ effective_date: "2026-03-01", work_schedule: schedule.name, employment_type: "main" }, "employees", 1);
		await desk.write();
		await desk.post();
		const now = await api.get_doc("Employee", e.name);
		expect(now.state, "після переведення працює").toBe("working");
		expect(now.department, "поточний підрозділ — новий").toBe(dep2.name);
		expect(now.position, "поточна посада — нова").toBe(pos2.name);
		const history = await api.list("Employee History", { filters: { employee: e.name }, fields: ["period", "is_working", "department", "position", "work_schedule"], order_by: "period asc" });
		expect(history, "прийом і переведення: два записи кадрових даних").toHaveLength(2);
		expect(history[1]).toMatchObject({ period: "2026-03-01", is_working: 1, department: dep2.name, position: pos2.name, work_schedule: schedule.name });
		expect(history[0]).toMatchObject({ period: "2026-01-01", department: staff.department.name });
	});

	await test.step("звільнення: підстава обов'язкова, запис «не працює», стан «Звільнено»", async () => {
		await expect(api.submit({ doctype: "Hire Transfer Dismissal", operation_kind: "dismissal", organization: r.organization, posting_date: "2026-04-30", employees: [{ employee: e.name, effective_date: "2026-04-30" }] })).rejects.toThrow(/Вкажіть підставу звільнення \(рядок 1\)/);
		await desk.new_doc("Hire Transfer Dismissal");
		await desk.select("operation_kind", "Звільнення");
		if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
		await desk.add_row("employees");
		await desk.fill_cell("employees", 1, "employee", last, { link: true });
		await desk.model_set({ effective_date: "2026-04-30", dismissal_reason: "ст. 38 КЗпП (за власним бажанням)" }, "employees", 1);
		await desk.write();
		await desk.post();
		const now = await api.get_doc("Employee", e.name);
		expect(now.state).toBe("dismissed");
		expect(now.dismissal_date).toBe("2026-04-30");
		const history = await api.list("Employee History", { filters: { employee: e.name }, fields: ["period", "is_working", "department", "position"], order_by: "period asc" });
		expect(history, "три записи кадрових даних").toHaveLength(3);
		expect(history[2], "звільнення: «не працює» з поточними підрозділом і посадою").toMatchObject({ period: "2026-04-30", is_working: 0, department: dep2.name, position: pos2.name });
	});

	await test.step("звільненого не можна ні перевести, ні звільнити вдруге", async () => {
		const doc = (kind, extra) => ({ doctype: "Hire Transfer Dismissal", operation_kind: kind, organization: r.organization, posting_date: "2026-05-05", employees: [{ employee: e.name, effective_date: "2026-05-05", ...extra }] });
		await expect(api.submit(doc("transfer", { department: dep2.name, position: pos2.name, work_schedule: schedule.name, employment_type: "main" }))).rejects.toThrow(/не працює/);
		await expect(api.submit(doc("dismissal", { dismissal_reason: "ст. 38 КЗпП" }))).rejects.toThrow(/не працює/);
	});
});

// the question «Перезаповнити таблицю?» is a handled NeedConfirmation, the desk prints it to the console
test.describe("ZAR-03", () => {
	test.use({ ignore_console: [/Перезаповнити таблицю/] });
	test("ZAR-03 Табель", async ({ page, desk, api, tag }) => {
	const staff = await Z.make_staff(api, tag, { salary: 0 });
	const e = staff.employee;
	const month = "2026-03-01";

	await desk.open();
	await test.step("табель підрозділу за березень 2026: «Заповнити за графіком»", async () => {
		// a change of the organization or the department clears / refills the table after a confirmation (табель.md, «Організація», «Підрозділ»)
		const yes = async () => {
			await page.getByRole("dialog").getByRole("button", { name: "Так", exact: true }).click({ timeout: 4000 }).catch(() => {});
			await desk.idle();
		};
		await desk.new_doc("Timesheet");
		await yes();
		if (!(await desk.value("organization"))) {
			await desk.fill_link("organization", DATA.organization);
			await yes();
		}
		// the month is typed as a user does, then the department: the table of the month is refilled after the confirmation
		const month_input = desk.input("period_month");
		await month_input.click();
		await month_input.press("Control+a");
		await month_input.pressSequentially("01-03-2026", { delay: 30 });
		await month_input.press("Tab");
		await yes();
		await desk.fill_link("department", staff.department.title);
		await yes();
		await desk.write();
		// BUG ZAR-03-1: команди форми табеля не показані на панелі форми — docs/тестування/дефекти/ZAR-03-1.md
		expect.soft(await Z.command(desk, "Заповнити за графіком"), "BUG ZAR-03-1: команда «Заповнити за графіком» є на панелі форми").toBe(true);
		await expect.poll(() => desk.doc().then((d) => (d.days || []).length), { message: "рядки «Дні»" }).toBe(31);
	});

	await test.step("А1: години графіка, «Працював» у робочі дні, «Вихідний» у суботу й неділю; підсумок годин", async () => {
		const days = (await desk.doc()).days;
		let worked = 0;
		for (const d of days) {
			const weekday = new Date(`${d.work_date}T00:00:00Z`).getUTCDay();
			const off = weekday === 0 || weekday === 6;
			expect(d.employee).toBe(e.name);
			expect(d.hours, `години ${d.work_date}`).toBe(off ? 0 : 8);
			expect(d.mark, `позначка ${d.work_date}`).toBe(off ? "day_off" : "worked");
			if (!off) worked += 8;
		}
		expect(worked, "березень 2026: 22 робочі дні × 8 годин").toBe(176);
		await desk.write();
		await desk.post();
		const saved = await api.get_doc("Timesheet", (await desk.doc()).name);
		expect(saved.total_hours, "всього годин = Σ годин із позначкою «Працював»").toBe(176);
		expect(saved.docstatus).toBe(1);
	});

	await test.step("другий табель підрозділу за той самий місяць не проводиться", async () => {
		const r = await refs(api);
		await expect(
			api.submit({ doctype: "Timesheet", organization: r.organization, department: staff.department.name, period_month: month, posting_date: "2026-03-31", days: [{ employee: e.name, work_date: "2026-03-02", mark: "worked", hours: 8 }] })
		).rejects.toThrow(/уже проведено/);
	});
});
});

const MONTH = "2026-03-01";
const MONTH_END = "2026-03-31";

// the posted accrual of one salary row with the amounts of docs/зарплата/нарахування-зарплати.md А5–А9 (ПДФО 18 %, ВЗ 5 %, ЄСВ 22 %),
// written explicitly: the preconditions of ZAR-05, ZAR-06 do not depend on the calculation the ZAR-04 scenario checks
async function post_accrual(api, staff, amount = 20000) {
	const r = await refs(api);
	const settings = await api.get_doc("HiveFirm Settings", "HiveFirm Settings");
	const kind = (name) => api.get_doc("Earning Deduction Kind", name);
	const salary = await kind("salary");
	const e = staff.employee.name;
	const analytics = { department: staff.department.name, business_line: settings.default_business_line };
	const pit = Z.r2((amount * 18) / 100);
	const levy = Z.r2((amount * 5) / 100);
	return api.submit({
		doctype: "Payroll Accrual", organization: r.organization, pay_period: MONTH, posting_date: MONTH_END, department: staff.department.name,
		accruals: [{ employee: e, earning_kind: "salary", rate: amount, amount, income_expense_item: salary.income_expense_item, ...analytics }],
		deductions: [
			{ employee: e, earning_kind: "pit", base_amount: amount, rate_percent: 18, amount: pit },
			{ employee: e, earning_kind: "military_levy", base_amount: amount, rate_percent: 5, amount: levy },
		],
		contributions: [{ employee: e, earning_kind: "ssc", base_amount: amount, rate_percent: 22, amount: Z.r2((amount * 22) / 100), income_expense_item: salary.income_expense_item, ...analytics }],
	});
}

test("ZAR-04 Нарахування зарплати: оклад, ПДФО, військовий збір, ЄСВ", async ({ page, desk, api, tag }) => {
	// BUG ZAR-04-1: команди «Заповнити», «Розрахувати утримання» не показані на панелі форми — docs/тестування/дефекти/ZAR-04-1.md
	const staff = await Z.make_staff(api, tag, { salary: 20000 });
	const e = staff.employee.name;

	await desk.open();
	await test.step("нове нарахування за березень 2026 по підрозділу; «Заповнити» — оклад за плановими нарахуваннями (А1, А2)", async () => {
		await desk.new_doc("Payroll Accrual");
		await desk.window_button(desk.active(), "max");
		if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
		await desk.model_set({ pay_period: MONTH, posting_date: MONTH_END });
		await desk.fill_link("department", staff.department.title);
		await desk.write();
		expect.soft(await Z.command(desk, "Заповнити"), "BUG ZAR-04-1: команда «Заповнити» є на панелі форми").toBe(true);
		await expect.poll(() => desk.doc().then((d) => (d.accruals || []).length), { message: "рядки нарахувань" }).toBe(1);
		const row = (await desk.doc()).accruals[0];
		expect(row.employee).toBe(e);
		expect(row.earning_kind).toBe("salary");
		expect(row.rate, "ставка = оклад").toBe(20000);
		// А1: «qty і amount — за способом (А2–А4)»; BUG ZAR-04-2: «Заповнити» лишає суму окладу 0 — docs/тестування/дефекти/ZAR-04-2.md
		expect.soft(row.amount, "BUG ZAR-04-2: після «Заповнити» сума окладу = оклад (повний місяць без табеля)").toBe(20000);
		// далі сценарій іде з окладом, внесеним у рядок вручну
		if (row.amount !== 20000) await desk.model_set({ amount: 20000 }, "accruals", 1);
		expect(await desk.row_value("accruals", 1, "amount"), "повний місяць без табеля: сума = оклад").toBe(20000);
	});

	await test.step("«Розрахувати утримання»: ПДФО 18 %, військовий збір 5 %, ЄСВ 22 % (А5–А7)", async () => {
		expect.soft(await Z.command(desk, "Розрахувати утримання"), "BUG ZAR-04-1: команда «Розрахувати утримання» є на панелі форми").toBe(true);
		await expect.poll(() => desk.doc().then((d) => (d.deductions || []).length), { message: "рядки утримань" }).toBe(2);
		const d = await desk.doc();
		const by = (rows, kind) => rows.find((x) => x.earning_kind === kind);
		expect(by(d.deductions, "pit"), "ПДФО = 20 000 × 18 %").toMatchObject({ employee: e, base_amount: 20000, rate_percent: 18, amount: 3600 });
		expect(by(d.deductions, "military_levy"), "ВЗ = 20 000 × 5 %").toMatchObject({ employee: e, base_amount: 20000, rate_percent: 5, amount: 1000 });
		expect(d.contributions, "один внесок ЄСВ").toHaveLength(1);
		expect(d.contributions[0], "ЄСВ = 20 000 × 22 % (база між мінімальною 8 647 і максимальною 129 705)").toMatchObject({ employee: e, earning_kind: "ssc", base_amount: 20000, rate_percent: 22, amount: 4400, department: staff.department.name });
		expect(d.contributions[0].business_line, "напрям діяльності внеску — з рядка нарахування").toBe(d.accruals[0].business_line);
		expect(d.contributions[0].income_expense_item, "А8: стаття витрат внеску — з рядка нарахування").toBe(d.accruals[0].income_expense_item);
	});

	let name;
	await test.step("підсумки: нараховано 20 000, утримано 4 600, до виплати 15 400, ЄСВ 4 400 (ЄСВ не зменшує виплату)", async () => {
		await desk.write();
		const d = await desk.doc();
		name = d.name;
		expect(d).toMatchObject({ total_accrued: 20000, total_withheld: 4600, total_net: 15400, total_ssc: 4400 });
		expect(d.employee_totals).toHaveLength(1);
		expect(d.employee_totals[0]).toMatchObject({ employee: e, accrued: 20000, withheld: 4600, net_pay: 15400, ssc: 4400 });
	});

	await test.step("проведення: нарахування й утримання в регістрі, борг до виплати 15 400 без ЄСВ, витрати", async () => {
		await desk.post();
		const register = await Z.rows_of(api, "Payroll Register", name);
		const sum = (kind) => Z.r2(register.filter((x) => x.record_kind === kind).reduce((s, x) => s + Number(x.amount), 0));
		expect([sum("accrued"), sum("withheld"), sum("employer_contribution")], "регістр «Нарахування і утримання»").toEqual([20000, 4600, 4400]);
		expect(register.every((x) => x.employee === e && String(x.pay_period).slice(0, 10) === MONTH)).toBe(true);
		const settlements = await Z.rows_of(api, "Payroll Settlements", name);
		expect(settlements, "розрахунки з персоналом: один рух").toHaveLength(1);
		expect(settlements[0]).toMatchObject({ employee: e, direction: "receipt", amount: 15400 });
		expect(await Z.debt(api, e, MONTH), "борг перед співробітником").toBe(15400);
		const expense = await Z.rows_of(api, "Income Expense", name);
		expect(Z.r2(expense.reduce((s, x) => s + Number(x.expense), 0)), "витрати: оклад + ЄСВ").toBe(24400);
	});
});

// «Видаток з каси» на підставі затвердженої відомості (платіжна-відомість.md, «Введення на підставі»): the command of the statement
// form «Створити на підставі»; the values of the new payout are what the server command of the basis gives (make_payout).
// Returns the draft the server made; the form of the payout is the active window.
async function open_payout(desk, api, statement) {
	await desk.open_form("Payroll Statement", statement);
	const basis = desk.active().locator(".page-head").getByRole("button", { name: "Створити на підставі", exact: true }).filter({ visible: true }).first();
	const offered = await basis.isVisible().catch(() => false);
	expect.soft(offered, "BUG ZAR-05-2: у формі затвердженої відомості є команда «Створити на підставі» (Видаток з каси)").toBe(true);
	const draft = await api.call("hivefirm.payroll.doctype.payroll_statement.payroll_statement.make_payout", { name: statement });
	if (offered) await desk.create_on_basis("Видаток з каси", "Cash Payment");
	else {
		await desk.new_doc("Cash Payment");
		const { operation_kind, payroll_sheet, organization, cash_box, cash_flow_item, document_amount } = draft;
		await desk.model_set({ operation_kind, payroll_sheet, organization, cash_box, cash_flow_item, document_amount });
	}
	return draft;
}

// the payout form written and posted; amount — a part of the remainder
async function post_payout_form(desk, amount) {
	await desk.window_button(desk.active(), "max");
	if (amount !== undefined) await desk.model_set({ document_amount: amount });
	// the header values a payout must have (валюта, курс, кому видано) when the form has not set them
	const doc = await desk.doc();
	const fix = {};
	if (!doc.currency) fix.currency = "UAH";
	if (!doc.exchange_rate) fix.exchange_rate = 1;
	if (!doc.exchange_multiplicity) fix.exchange_multiplicity = 1;
	if (!doc.issued_to) fix.issued_to = "за відомістю";
	if (Object.keys(fix).length) await desk.model_set(fix);
	await desk.write();
	await desk.post();
	return (await desk.doc()).name;
}

test("ZAR-05 Платіжна відомість і виплата (каса): борг перед персоналом закривається", async ({ page, desk, api, tag }) => {
	// BUG ZAR-05-1: команди форми відомості («Заповнити за нарахуванням», «Затвердити») не показані на панелі — docs/тестування/дефекти/ZAR-05-1.md
	const r = await refs(api);
	const staff = await Z.make_staff(api, tag, { salary: 20000 });
	const e = staff.employee.name;
	const accrual = await post_accrual(api, staff);
	expect(await Z.debt(api, e, MONTH), "до відомості: борг = до виплати нарахування (оклад − ПДФО − ВЗ)").toBe(15400);

	await desk.open();
	let name;
	await test.step("нова відомість за березень: каса, на підставі нарахування; рядки за нарахуванням (А2)", async () => {
		await desk.new_doc("Payroll Statement");
		await desk.window_button(desk.active(), "max");
		if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
		await desk.model_set({ pay_period: MONTH, payout_method: "cash", cash_account_type: "Cash Box", cash_account: r.cash_box, payroll_accrual: accrual.name });
		await desk.write();
		expect.soft(await Z.command(desk, "Заповнити за нарахуванням"), "BUG ZAR-05-1: команда «Заповнити за нарахуванням» є на панелі форми").toBe(true);
		await expect.poll(() => desk.doc().then((d) => (d.employees || []).length), { message: "рядки «Працівники»" }).toBe(1);
		const row = (await desk.doc()).employees[0];
		expect(row.employee).toBe(e);
		expect(row.amount, "до виплати = борг співробітника").toBe(15400);
		await desk.write();
		const d = await desk.doc();
		name = d.name;
		expect(d.employees[0].balance, "борг на дату — з регістру розрахунків").toBe(15400);
		expect(d.total_amount).toBe(15400);
		expect(d.state, "до затвердження — чернетка").toBe("draft");
	});

	await test.step("«Затвердити»: стан «Затверджена», виплати ще немає", async () => {
		expect.soft(await Z.command(desk, "Затвердити"), "BUG ZAR-05-1: команда «Затвердити» є на панелі форми").toBe(true);
		await expect.poll(async () => (await api.get_doc("Payroll Statement", name)).state, { message: "стан відомості" }).toBe("approved");
		expect((await api.get_doc("Payroll Statement", name)).paid_amount).toBe(0);
	});

	await test.step("перша виплата 5 000 «Створити виплату» → видаток з каси: відомість «Виплачена частково»", async () => {
		const draft = await open_payout(desk, api, name);
		expect(draft, "виплата за відомістю: вид «Виплата зарплати», відомість, каса, сума — залишок").toMatchObject({ operation_kind: "payroll", payroll_sheet: name, cash_box: r.cash_box, document_amount: 15400 });
		await post_payout_form(desk, 5000);
		const s = await api.get_doc("Payroll Statement", name);
		expect(s.state).toBe("partially_paid");
		expect(s.paid_amount).toBe(5000);
		expect(s.employees[0].paid, "виплачено по рядку співробітника").toBe(5000);
		expect(await Z.debt(api, e, MONTH), "борг зменшився на виплату").toBe(10400);
	});

	await test.step("виплата більша за залишок відомості не проводиться", async () => {
		await expect(
			api.submit({ doctype: "Cash Payment", operation_kind: "payroll", payroll_sheet: name, organization: r.organization, cash_box: r.cash_box, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, document_amount: 10400.01, issued_to: "за відомістю", cash_flow_item: (await api.list("Cash Flow Item", { fields: ["name"], limit: 1 }))[0].name })
		).rejects.toThrow(/перевищує залишок|залишку/);
	});

	await test.step("друга виплата на залишок 10 400: відомість «Виплачена», борг закрито", async () => {
		const draft = await open_payout(desk, api, name);
		expect(draft.document_amount, "сума — залишок після першої виплати").toBe(10400);
		await post_payout_form(desk);
		const s = await api.get_doc("Payroll Statement", name);
		expect(s.state).toBe("paid");
		expect(s.paid_amount).toBe(15400);
		expect(s.employees[0].paid).toBe(15400);
		expect(await Z.debt(api, e, MONTH), "борг перед співробітником закрито").toBe(0);
		const paid = await api.list("Payroll Settlements", { filters: { employee: e, direction: "expense" }, fields: ["amount"] });
		expect(Z.r2(paid.reduce((t, x) => t + Math.abs(Number(x.amount)), 0)), "виплати в регістрі розрахунків: Видаток").toBe(15400);
	});

	await test.step("відомість «Виплачена» не повертається в чернетку", async () => {
		await expect(api.call("run_doc_method", { docs: JSON.stringify(await api.get_doc("Payroll Statement", name)), method: "back_to_draft" })).rejects.toThrow();
	});
});

// an approved cash statement of the accrual and a posted payout of `paid` on it (preconditions of ZAR-06)
async function pay_through_cash(api, staff, accrual, paid) {
	const r = await refs(api);
	const statement = await api.insert({
		doctype: "Payroll Statement", organization: r.organization, pay_period: MONTH, posting_date: MONTH_END, payout_method: "cash", cash_account_type: "Cash Box", cash_account: r.cash_box,
		payroll_accrual: accrual.name, employees: [{ employee: staff.employee.name, amount: 15400 }],
	});
	await api.call("run_doc_method", { docs: JSON.stringify(statement), method: "approve" });
	const draft = await api.call("hivefirm.payroll.doctype.payroll_statement.payroll_statement.make_payout", { name: statement.name });
	return api.submit({ ...draft, doctype: "Cash Payment", currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, issued_to: "за відомістю", document_amount: paid });
}

test("ZAR-06 Розрахунковий листок і зведення нарахувань", async ({ page, desk, api, tag }) => {
	const r = await refs(api);
	const staff = await Z.make_staff(api, tag, { salary: 20000 });
	const e = staff.employee.name;
	const accrual = await post_accrual(api, staff);
	await pay_through_cash(api, staff, accrual, 5000);

	await desk.open();
	const only = (rows, employee) => rows.filter((x) => x.employee === employee);
	// the user chooses the organization and the month first, then the employee: a change of the organization clears the employee
	// (звіт-розрахунковий-листок.md, «Поведінка параметрів»), so the employee is set after the report is formed
	const slip = async (values = {}) => {
		await S.report(desk, "Payslip", { pay_period: MONTH, organization: r.organization });
		// BUG ZAR-06-2: вибір співробітника у відборі звіту не приймається (перевірка посилання очищує значення) — docs/тестування/дефекти/ZAR-06-2.md
		const picked = await desk.fill_link("employee", staff.employee.title).then(() => true, () => false);
		expect.soft(picked, "BUG ZAR-06-2: співробітника можна вибрати у відборі звіту").toBe(true);
		if (values.show_contributions) await page.evaluate(() => frappe.query_report.set_filter_value("show_contributions", 1));
		await page.waitForTimeout(800);
		await page.evaluate(() => { frappe.query_report.refresh(); });
		await page.waitForTimeout(500);
		return desk.report_rows();
	};

	await test.step("розрахунковий листок співробітника за березень 2026: відбір по співробітнику", async () => {
		const rows = await slip();
		// відбір «Співробітник» залишає листок лише цього співробітника (звіт-розрахунковий-листок.md, «Параметри і відбори»);
		// без відбору звіт дає листки всіх співробітників, тому далі беруться рядки цього співробітника
		// відбір «Співробітник» залишає листок лише цього співробітника (звіт-розрахунковий-листок.md, «Параметри і відбори»)
		expect.soft([...new Set(rows.map((x) => x.employee))], "BUG ZAR-06-2: відбір по співробітнику залишає лише його листок").toEqual([e]);
		const mine = only(rows, e);
		const row = (section, kind) => mine.find((x) => x.section === section && (kind ? x.earning_kind === kind : x.indent === 0));
		expect(row("accrued").amount, "Нараховано").toBe(20000);
		expect(row("accrued", "salary").amount, "оклад").toBe(20000);
		expect(row("withheld").amount, "Утримано = ПДФО + ВЗ").toBe(4600);
		expect(row("withheld", "pit").amount, "ПДФО").toBe(3600);
		expect(row("withheld", "military_levy").amount, "ВЗ").toBe(1000);
		expect(mine.some((x) => x.section === "employer_contribution"), "внески роботодавця за замовчуванням не показані").toBe(false);
		const debt = row("settlements");
		expect(debt.balance_open, "борг на початок").toBe(0);
		expect(debt.net_accrued, "нараховано до виплати = оклад − ПДФО − ВЗ (ЄСВ не входить)").toBe(15400);
		// BUG ZAR-06-1: «Виплачено» не враховує проведену виплату — docs/тестування/дефекти/ZAR-06-1.md
		expect.soft(debt.paid, "BUG ZAR-06-1: Виплачено = проведений видаток з каси").toBe(5000);
		expect.soft(debt.balance_close, "BUG ZAR-06-1: борг на кінець = 15 400 − 5 000").toBe(10400);
	});

	await test.step("з внесками роботодавця: ЄСВ 4 400 окремим розділом", async () => {
		const rows = await slip({ show_contributions: 1 });
		const mine = only(rows, e);
		expect(mine.find((x) => x.section === "employer_contribution" && x.indent === 0)?.amount).toBe(4400);
		expect(mine.find((x) => x.section === "employer_contribution" && x.earning_kind === "ssc")?.amount).toBe(4400);
	});

	await test.step("зведення нарахувань: підрозділ → вид; нараховано, утримано, до виплати, ЄСВ, загальні витрати", async () => {
		await S.report(desk, "Payroll Summary", { period: { from: MONTH, to: MONTH_END }, organization: r.organization });
		// the employee is chosen after the organization (a change of the organization clears it: звіт-зведення-нарахувань.md, «Поведінка параметрів»)
		await page.evaluate((v) => frappe.query_report.set_filter_value({ employee: v }), e);
		await page.waitForTimeout(800);
		await page.evaluate(() => { frappe.query_report.refresh(); });
		await page.waitForTimeout(800);
		const rows = await desk.report_rows();
		const group = rows.find((x) => x.is_group && x.department === staff.department.name);
		expect(group, "рядок підрозділу").toBeTruthy();
		expect(group).toMatchObject({ accrued: 20000, withheld: 4600, net: 15400, employer_contribution: 4400, total_cost: 24400 });
		const kind = (k) => rows.find((x) => !x.is_group && x.earning_kind === k);
		expect(kind("salary")).toMatchObject({ accrued: 20000 });
		expect(kind("pit")).toMatchObject({ withheld: 3600 });
		expect(kind("military_levy")).toMatchObject({ withheld: 1000 });
		expect(kind("ssc")).toMatchObject({ employer_contribution: 4400, total_cost: 4400 });
		expect(rows.find((x) => x.is_total), "загальний підсумок").toMatchObject({ accrued: 20000, withheld: 4600, net: 15400, employer_contribution: 4400, total_cost: 24400 });
		expect(group.accrued_2026_03, "колонка місяця").toBe(20000);
		// перевірка правильності: net за період = Прихід регістру розрахунків документів нарахування
		const receipts = await api.list("Payroll Settlements", { filters: { employee: e, direction: "receipt" }, fields: ["amount"] });
		expect(group.net, "net = Прихід регістру «Розрахунки з персоналом»").toBe(Z.r2(receipts.reduce((t, x) => t + Number(x.amount), 0)));
	});
});
