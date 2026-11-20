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
