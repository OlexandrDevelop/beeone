// Helpers of the section 11 «Зарплата і кадри» scenarios (scenarios/zar.spec.js): staff and payroll data through the API.
// The action under test is done in the browser; these only prepare the preconditions and read the registers.
const { DATA, refs } = require("./data");

const r2 = (x) => Math.round((x + Number.EPSILON) * 100) / 100;

// the unique tag of a run as letters only (names of a person accept letters, apostrophe, hyphen, space — docs/зарплата/фізичні-особи.md)
function letters(tag) {
	const alphabet = "абвгдежзиклмнопрстуфхцчшщюя".slice(0, 26);
	let n = [...tag.replace(/^E2E-/, "")].reduce((s, c) => s * 36n + BigInt(parseInt(c, 36) || 0), 0n);
	let out = "";
	do {
		out += alphabet[Number(n % 26n)];
		n /= 26n;
	} while (n > 0n);
	return out;
}

// a valid РНОКПП: days since 1899-12-31, 3 random digits, the sex digit (odd — male), the check digit (docs/зарплата/фізичні-особи.md)
function make_tax_id(birth_date = "1990-05-15", gender = "male") {
	const days = Math.round((Date.parse(birth_date) - Date.parse("1899-12-31")) / 86400000);
	const sex = (gender === "male" ? [1, 3, 5, 7, 9] : [0, 2, 4, 6, 8])[Math.floor(Math.random() * 5)];
	const body = String(days).padStart(5, "0") + String(Math.floor(Math.random() * 1000)).padStart(3, "0") + sex;
	const w = [-1, 5, 7, 9, 4, 6, 10, 5, 7];
	return body + String(([...body].reduce((s, d, i) => s + +d * w[i], 0) % 11) % 10);
}

// last day of the month YYYY-MM-01
function month_end(month) {
	const d = new Date(Date.UTC(+month.slice(0, 4), +month.slice(5, 7), 0));
	return d.toISOString().slice(0, 10);
}

async function make_individual(api, tag, values = {}) {
	// a random birth date of an adult (1970…1999): the РНОКПП is made of the date and 3 random digits, so a fixed date would collide
	const birth_date = values.birth_date || new Date(Date.UTC(1970, 0, 1) + Math.floor(Math.random() * 10950) * 86400000).toISOString().slice(0, 10);
	return api.insert({
		doctype: "Individual", last_name: `Тест${letters(tag)}`, first_name: "Петро", middle_name: "Олексійович", birth_date, gender: "male",
		tax_id: make_tax_id(birth_date), documents: [{ kind: "passport_book", series: "КА", number: String(100000 + Math.floor(Math.random() * 899999)) }], ...values,
	});
}

async function make_position(api, tag, values = {}) {
	return api.insert({ doctype: "Position", title: `Посада ${tag}`, ...values });
}

// a department of the test (Business Unit «Підрозділ»)
async function make_department(api, tag, values = {}) {
	return api.insert({ doctype: "Business Unit", title: `Відділ ${tag}`, unit_type: "department", ...values });
}

// a five-day work schedule, 8 hours a day (the standard week of docs/зарплата/графіки-роботи.md)
async function make_schedule(api, tag, values = {}) {
	const weekdays = [1, 2, 3, 4, 5, 6, 7].map((weekday) => (weekday < 6 ? { weekday, hours: 8, start_time: "09:00:00", end_time: "18:00:00" } : { weekday, hours: 0 }));
	return api.insert({ doctype: "Work Schedule", title: `Графік ${tag}`, schedule_type: "five_day", weekdays, ...values });
}

// an employee (not hired yet): a new individual, the main place of work, the cash payout
async function make_employee(api, tag, values = {}) {
	const r = await refs(api);
	const individual = values.individual || (await make_individual(api, tag, values.person || {})).name;
	const { person, ...own } = values;
	return api.insert({ doctype: "Employee", individual, organization: r.organization, employment_type: "main", payout_method: "cash", ...own, individual });
}

// a hire document posted through the API: rows [{ employee, effective_date, department, position, salary_amount }]
async function hire(api, rows, values = {}) {
	const r = await refs(api);
	return api.submit({
		doctype: "Hire Transfer Dismissal", operation_kind: "hire", organization: r.organization, posting_date: rows[0].effective_date,
		employees: rows.map((x) => ({ employment_type: "main", ...x })), ...values,
	});
}

// an employee hired from `from` (YYYY-MM-DD) in a new department with a position and a planned salary
async function make_staff(api, tag, { salary = 20000, from = "2026-01-01", employee = {}, kind = "salary" } = {}) {
	const department = await make_department(api, tag);
	const position = await make_position(api, tag);
	const schedule = await make_schedule(api, tag);
	const e = await make_employee(api, tag, employee);
	await hire(api, [{ employee: e.name, effective_date: from, department: department.name, position: position.name, work_schedule: schedule.name }]);
	if (salary) await api.insert({ doctype: "Planned Earnings", employee: e.name, earning_kind: kind, period: from, is_active: 1, amount: salary });
	return { employee: await api.get_doc("Employee", e.name), department, position, schedule };
}

// rows of a register by the registrar
const rows_of = (api, register, registrar) => api.list(register, { filters: { registrar }, fields: ["*"], order_by: "creation asc" });

// debt to the employee in «Розрахунки з персоналом»: the plain sum of the amounts (Прихід — борг, Видаток — виплата, written negative: docs/05-платформа.md)
async function debt(api, employee, pay_period) {
	const rows = await api.list("Payroll Settlements", { filters: { employee, ...(pay_period ? { pay_period } : {}) }, fields: ["amount"] });
	return r2(rows.reduce((s, x) => s + Number(x.amount), 0));
}

// a command of the form by its text: the button of the form bar the user sees, or — when the shell draws no such button —
// the custom button of the form model clicked programmatically so that the scenario goes on past the defect.
// Returns true when the user could click the command, false when only the programmatic click was possible
// (the scenario notes it with expect.soft(await Z.command(…), "BUG …").toBe(true)).
async function command(desk, label) {
	const head = desk.active().locator(".page-head");
	const button = head.getByRole("button", { name: label, exact: true }).filter({ visible: true }).first();
	// the confirmation of a command (Перезаповнити…?) is answered
	const confirm = async () => {
		const yes = desk.page.locator(".modal.show .btn-primary, .bo-sheet .bo-btn--primary, .bo-dialog .bo-btn--primary").or(desk.page.getByRole("dialog").getByRole("button", { name: "Так", exact: true })).filter({ visible: true }).first();
		if (await yes.waitFor({ state: "visible", timeout: 2500 }).then(() => true, () => false)) await yes.click();
		await desk.idle();
	};
	if (await button.isVisible().catch(() => false)) {
		await button.click();
		await confirm();
		return true;
	}
	// a command of a named group of the form (Заповнити > Заповнити за боргом) is in the menu of the group
	const menus = head.locator('button[aria-haspopup="menu"]').filter({ visible: true });
	for (let i = 0, n = await menus.count(); i < n; i++) {
		await menus.nth(i).click();
		const item = desk.page.getByRole("menu").filter({ visible: true }).getByRole("button", { name: label, exact: true }).first();
		if (await item.isVisible().catch(() => false)) {
			await item.click();
			await confirm();
			return true;
		}
		await desk.page.keyboard.press("Escape");
	}
	const fired = await desk.page.evaluate((l) => {
		const key = Object.keys(cur_frm.custom_buttons || {}).find((k) => k === l || k.endsWith(`> ${l}`));
		if (!key) return false;
		cur_frm.custom_buttons[key].trigger("click");
		return true;
	}, label);
	if (!fired) throw new Error(`команди «${label}» немає на формі`);
	await confirm();
	return false;
}

module.exports = {
	command, r2, letters, make_tax_id, month_end, make_individual, make_position, make_department, make_schedule, make_employee, hire, make_staff, rows_of, debt, DATA };
