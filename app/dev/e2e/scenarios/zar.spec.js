// Розділ 11 «Зарплата і кадри» docs/тестування/сценарії-e2e.md (ZAR-01…ZAR-06).
// Очікування — з docs/зарплата (фізичні-особи.md, співробітники.md, кадрове-переміщення.md, кадрові-дані.md, табель.md,
// нарахування-зарплати.md, платіжна-відомість.md, регістр-розрахунки-з-персоналом.md, звіт-розрахунковий-листок.md,
// звіт-зведення-нарахувань.md). Дані — через API з унікальним tag; основну дію сценарію користувач робить у формі.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs } = require("../lib/data");
const Z = require("../lib/zar");

test("ZAR-01 Фізособа і співробітник, прийом на роботу", async ({ page, desk, api, tag }) => {
	// BUG ZAR-01-1: форма не виконує «При зміні» (РНОКПП не заповнює дату народження і стать) — docs/тестування/дефекти/ZAR-01-1.md
	test.fail(true, "BUG ZAR-01-1");
	test.fail(true, "BUG ZAR-01-2");
	test.fail(true, "BUG ZAR-01-3");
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

test("ZAR-03 Табель", async ({ page, desk, api, tag }) => {
	test.fail(true, "BUG ZAR-03-1");
	const staff = await Z.make_staff(api, tag, { salary: 0 });
	const e = staff.employee;
	const month = "2026-03-01";

	await desk.open();
	await test.step("табель підрозділу за березень 2026: «Заповнити за графіком»", async () => {
		await desk.new_doc("Timesheet");
		if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
		await desk.fill_link("department", staff.department.title);
		await desk.model_set({ period_month: month });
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
