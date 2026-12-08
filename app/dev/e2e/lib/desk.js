// Helpers of the BeeOne shell for the scenarios: what a user does with the mouse and the keyboard.
// The locators are scoped to the active window (.bo-win.is-active): several windows are open at once.
const { expect } = require("@playwright/test");
const { ENV } = require("./env");

const WIN = ".bo-win";
const ACTIVE = ".bo-win.is-active";

class Desk {
	constructor(page, api) {
		this.page = page;
		this.api = api;
		// requests of the page to the server in flight (frappe.request.ajax_count can stay above zero after an aborted call)
		this.inflight = new Set();
		const api_call = (r) => /\/api\//.test(r.url()) && !/socket\.io/.test(r.url());
		page.on("request", (r) => api_call(r) && this.inflight.add(r));
		page.on("requestfinished", (r) => this.inflight.delete(r));
		page.on("requestfailed", (r) => this.inflight.delete(r));
	}

	// ---------------------------------------------------------------- login, desk

	// login through the login form (the fixture logs in through the API; this is for UI-001)
	async login_form(user = ENV.user, password = ENV.password) {
		await this.page.goto("/login");
		await this.page.locator("#login_email").fill(user);
		await this.page.locator("#login_password").fill(password);
		await this.page.locator("form button[type=submit]").first().click();
	}

	async logout() {
		await this.page.locator("#bo-rail .bo-avatar, #bo-rail .bo-rail-bottom button").first().click();
		await this.page.locator(".bo-menu-item[data-a='logout']").click();
		// «Ви впевнені, що хочете вийти?» — «Так»
		await this.page.locator(".modal.show").getByRole("button", { name: "Так", exact: true }).click();
		await this.page.waitForURL(/\/login/);
	}

	// the desk with the shell started and the server idle
	async open() {
		await this.page.goto("/desk");
		await this.shell_ready();
	}

	async shell_ready() {
		await this.page.waitForFunction(() => window.beeone && beeone.shell && beeone.shell.active && beeone.shell.sections && beeone.shell.sections.length, null, { timeout: 60000 });
		await this.idle();
	}

	// no request in flight for a moment and no window loader
	async idle() {
		const pending = () => [...this.inflight].map((r) => r.url().replace(/^.*\/api\//, "").slice(0, 400));
		await expect
			.poll(
				async () => {
					if (this.inflight.size) return pending();
					await this.page.waitForTimeout(250);
					return pending();
				},
				{ timeout: 60000, intervals: [100, 250, 500], message: "requests of the page in flight" }
			)
			.toEqual([]);
		await this.page.waitForFunction(() => window.frappe && !document.querySelector(".bo-win.is-active .bo-win-loader"), null, { timeout: 60000 });
	}

	// sections of the shell that open a panel: [{id, label, commands: [{label, type, target, column, group}]}]
	// («Головне» is the desktop button of the rail, T-2761: it has no panel)
	sections() {
		return this.page.evaluate(() =>
			beeone.shell.sections
				.filter((s) => !document.querySelector(`#bo-rail [data-section="${CSS.escape(s.id)}"][data-desktop]`))
				.map((s) => ({ id: s.id, label: s.label, commands: s.commands }))
		);
	}

	// ---------------------------------------------------------------- menu of sections

	rail_button(section) {
		return this.page.locator(`#bo-rail .bo-rail-btn[data-section="${section}"]`);
	}

	// opens the panel of a section (by id); returns the panel locator
	async open_section(section) {
		const panel = this.page.locator("#bo-panel");
		await this.rail_button(section).click();
		await expect(this.rail_button(section)).toHaveAttribute("aria-expanded", "true");
		await expect(panel).toBeVisible();
		return panel;
	}

	// a command of the opened panel by its label; the window it opens becomes active
	// (the desktop itself opens no window: { window: false })
	async run_command(label, { window = true } = {}) {
		await this.page.locator("#bo-panel .bo-fp-cmd", { has: this.page.locator(".bo-fp-lab", { hasText: new RegExp(`^${escape(label)}$`) }) }).first().click();
		await expect(this.page.locator("#bo-panel")).toBeHidden();
		if (window) await expect(this.active()).toBeVisible();
		await this.idle();
		return this.active();
	}

	// section → command, as a user goes through the menu
	async menu(section, label) {
		await this.open_section(section);
		return this.run_command(label);
	}

	// ---------------------------------------------------------------- windows

	windows() {
		return this.page.locator(WIN);
	}

	active() {
		return this.page.locator(ACTIVE);
	}

	window(key) {
		return this.page.locator(`${WIN}[data-key="${key}"]`);
	}

	task_buttons() {
		return this.page.locator("#bo-task-list .bo-task-btn");
	}

	task_button(key) {
		return this.page.locator(`#bo-task-list .bo-task-btn[data-key="${key}"]`);
	}

	// open a route in a window (as a link of the menu or of a field would): ["List", "Item"], ["Form", "Item", name]
	async open_route(route) {
		await this.page.evaluate((r) => beeone.shell.open(r), route);
		const key = route_key(route);
		await expect(this.page.locator(`${ACTIVE}[data-key^="${key}"]`)).toBeVisible();
		await this.idle();
		return this.active();
	}

	// the list window of a doctype (a hierarchical catalog opens its hierarchy view: List/<doctype>/Hierarchy);
	// the filters of a list are kept for the user between sessions: a scenario starts without them ({ clear: false } keeps them)
	async open_list(doctype, { clear = true } = {}) {
		if (clear) await this.forget_list_filters(doctype);
		await this.page.evaluate((r) => beeone.shell.open(r), ["List", doctype, "List"]);
		await expect(this.page.locator(`${ACTIVE}[data-key^="List/${doctype}/"]`)).toBeVisible();
		await expect(this.active().locator(".frappe-list")).toBeVisible();
		await this.idle();
		await expect(this.active().locator(".frappe-list")).toBeVisible();
		return this.active();
	}

	async open_form(doctype, name) {
		await this.open_route(["Form", doctype, name]);
		await this.form_ready();
		return this.active();
	}

	// a new form from the list, with the create button of the list (as a user does)
	async new_form(doctype) {
		await this.open_list(doctype);
		await this.active().locator(".primary-action").filter({ visible: true }).first().click();
		await this.form_ready();
		await expect.poll(() => this.page.evaluate(() => cur_frm && cur_frm.is_new())).toBeTruthy();
		return this.active();
	}

	// a new form at once (frappe.new_doc, as the create button of a list does)
	async new_doc(doctype) {
		await this.page.evaluate((d) => frappe.new_doc(d), doctype);
		await expect(this.page.locator(`${ACTIVE}[data-key^="Form/${doctype}/new-"]`)).toBeVisible();
		await this.form_ready();
		return this.active();
	}

	// a standard filter field of the list (the inputs above the list): type and wait for the list
	async list_filter(fieldname, value, scope = this.active()) {
		const input = scope.locator(`.standard-filter-section [data-fieldname="${fieldname}"] input`).filter({ visible: true }).first();
		await input.fill(String(value));
		await input.press("Enter");
		await this.page.waitForTimeout(600); // the list debounces its filter inputs
		await this.idle();
	}

	// the saved filters of the lists of a doctype (user settings of the test user) are dropped: set up before opening
	async forget_list_filters(doctype) {
		const views = { List: { filters: [] }, Hierarchy: { filters: [] }, Report: { filters: [] } };
		await this.api.call("frappe.model.utils.user_settings.save", { doctype, user_settings: JSON.stringify(views) });
		await this.page.evaluate((d) => window.frappe && frappe.model && frappe.model.user_settings && delete frappe.model.user_settings[d], doctype).catch(() => {});
	}

	// rows of the list (without its head row)
	// a Link filter of the list: type and pick the element from the drop-down list of the field
	async list_filter_link(fieldname, text, scope = this.active()) {
		const input = scope.locator(`.standard-filter-section [data-fieldname="${fieldname}"] input`).filter({ visible: true }).first();
		await input.click();
		await input.pressSequentially(text, { delay: 30 });
		const option = this.page.locator("[role=listbox] [role=option]").filter({ visible: true }).filter({ hasText: text }).first();
		await expect(option).toBeVisible();
		await option.click();
		await this.page.waitForTimeout(600);
		await this.idle();
	}

	list_rows(scope = this.active()) {
		return scope.locator(".frappe-list .list-row-container:has(.list-row-checkbox)").filter({ visible: true });
	}

	async form_ready() {
		await expect(this.active().locator(".form-layout")).toBeVisible();
		await this.idle();
	}

	// a point to drag a window by: its bar, or a free spot of the form head (form windows have no bar)
	drag_point(win) {
		return win.evaluate((el) => {
			const INTERACTIVE = "button, a, input, select, textarea, label, [role=button], [role=menuitem], [role=tab], .dropdown-menu, [contenteditable=true], [data-act]";
			const bar = el.querySelector(".bo-win-bar");
			const head = bar && bar.offsetParent ? bar : el.querySelector(".page-head");
			const r = head.getBoundingClientRect();
			for (let x = r.left + 8; x < r.right - 8; x += 6) {
				const y = r.top + r.height / 2;
				const t = document.elementFromPoint(x, y);
				if (t && el.contains(t) && !t.closest(INTERACTIVE)) return { x, y };
			}
			return null;
		});
	}

	// the window state through its own buttons
	async window_button(win, act) {
		await win.locator(`.bo-win-bar [data-act="${act}"]`).click();
	}

	// closes all windows without questions (the start of a step that needs an empty desk)
	async close_all() {
		await this.page.evaluate(() => beeone.shell.windows.list().forEach((w) => beeone.shell.windows.close(w.key, true)));
		await expect(this.windows()).toHaveCount(0);
	}

	// ---------------------------------------------------------------- form

	field(name, scope = this.active()) {
		const in_body = this.page.locator(`.bf-details-dlg .frappe-control[data-fieldname="${name}"], .modal .frappe-control[data-fieldname="${name}"]`).filter({ visible: true }).first();
		return scope.locator(`.frappe-control[data-fieldname="${name}"]`).or(in_body).filter({ visible: true }).first();
	}

	input(name, scope = this.active()) {
		return this.field(name, scope).locator("input, textarea, select").filter({ visible: true }).first();
	}

	// a Data, Int, Float, Currency, Date or Text field: type the value and leave the field
	async fill(name, value, scope = this.active()) {
		const input = this.input(name, scope);
		await input.click();
		await input.fill(String(value));
		await input.press("Tab");
	}

	async select(name, label, scope = this.active()) {
		await this.input(name, scope).selectOption({ label });
	}

	// a Link field: type, wait for the list of the field and pick the element with this text
	async fill_link(name, text, scope = this.active()) {
		const input = this.input(name, scope);
		await input.click();
		await input.fill("");
		await input.pressSequentially(text, { delay: 30 });
		const option = this.link_options(name, scope).filter({ hasText: text }).first();
		await expect(option).toBeVisible();
		await option.click();
		await expect(input).not.toHaveValue("");
	}

	// options of the drop-down list of a Link field
	link_options(name, scope = this.active()) {
		return this.field(name, scope).locator("[role=listbox] [role=option], .awesomplete li").filter({ visible: true });
	}

	// the value of the field in the form model
	value(name) {
		return this.page.evaluate((f) => cur_frm.doc[f], name);
	}

	doc() {
		return this.page.evaluate(() => JSON.parse(JSON.stringify(cur_frm.doc)));
	}

	async close_details() {
		await this.page.evaluate(() => {
			if (window.cur_frm && window.cur_frm.bf_details_dlg) {
				window.cur_frm.bf_details_dlg.close();
			}
		});
		await this.idle();
	}

	// tabs of the form (the shell draws its own tab bar; the Frappe one is hidden)
	async select_tab(label, scope = this.active()) {
		await this.close_details();
		await scope.getByRole("tab", { name: label }).filter({ visible: true }).first().click();
	}

	// Ctrl+S: save and wait until the form is not dirty
	async save() {
		await this.page.keyboard.press("Control+s");
		await expect.poll(() => this.page.evaluate(() => !cur_frm.is_new() && !cur_frm.is_dirty())).toBeTruthy();
		await this.idle();
	}

	// «Записати і закрити» of a catalog form: the window closes when the record is saved
	async save_and_close() {
		const key = await this.active().getAttribute("data-key");
		await this.active().locator(".page-head button", { hasText: "Записати і закрити" }).filter({ visible: true }).first().click();
		await expect(this.page.locator(`${WIN}[data-key="${key}"]`)).toHaveCount(0);
		await this.idle();
	}

	// проведення: the button «Провести» (without closing the window) and the question, if asked
	async post() {
		await this.active().locator(".page-head").getByRole("button", { name: "Провести", exact: true }).filter({ visible: true }).first().click();
		// a question before posting («Провести?»): the primary button of the dialog, whenever it comes
		const yes = this.page.locator(".modal.show .btn-primary, .bo-sheet .bo-btn--primary").filter({ visible: true }).first();
		await expect
			.poll(async () => {
				if (await yes.isVisible().catch(() => false)) await yes.click().catch(() => {});
				return this.page.evaluate(() => cur_frm.doc.docstatus);
			}, { timeout: 30000 })
			.toBe(1);
		await this.idle();
	}

	// ---------------------------------------------------------------- table parts (рядки редагуються в комірках)

	grid(table, scope = this.active()) {
		return this.field(table, scope);
	}

	rows(table, scope = this.active()) {
		return this.grid(table, scope).locator(".grid-body .grid-row");
	}

	row(table, idx, scope = this.active()) {
		return this.grid(table, scope).locator(`.grid-body .grid-row[data-idx="${idx}"]`);
	}

	cell(table, idx, fieldname, scope = this.active()) {
		return this.row(table, idx, scope).locator(`[data-fieldname="${fieldname}"]`).first();
	}

	// a command of the table toolbar «Команди таблиці»: Додати, Скопіювати, Перемістити вгору/вниз, Видалити рядок
	table_command(name, scope = this.active()) {
		return scope.getByRole("toolbar", { name: "Команди таблиці" }).getByRole("button", { name, exact: true }).filter({ visible: true }).first();
	}

	async add_row(table, scope = this.active()) {
		const before = await this.rows(table, scope).count();
		const btn = this.table_command("Додати", scope);
		await btn.click();
		if ((await this.rows(table, scope).count()) === before) {
			await btn.evaluate((el) => el.click());
		}
		await expect(this.rows(table, scope)).toHaveCount(before + 1);
		return before + 1;
	}

	// makes a row current (its number cell) and runs a command of the table on it
	async row_command(table, idx, name, scope = this.active()) {
		await this.row(table, idx, scope).locator(".row-index").first().click();
		await this.table_command(name, scope).click();
		const yes = this.page.locator(".modal.show").getByRole("button", { name: "Так", exact: true });
		if (await yes.isVisible({ timeout: 1500 }).catch(() => false)) await yes.click();
	}

	// a cell: click it, type the value; for a Link column pick the option with this text
	async fill_cell(table, idx, fieldname, value, { link = false, last = false } = {}, scope = this.active()) {
		const cell = this.cell(table, idx, fieldname, scope);
		await cell.click();
		const input = cell.locator("input, textarea, select").filter({ visible: true }).first();
		await expect(input).toBeVisible();
		await input.fill("");
		if (link) {
			await input.pressSequentially(String(value), { delay: 30 });
			const option = this.page.locator("[role=listbox] [role=option], .awesomplete li").filter({ visible: true }).filter({ hasText: String(value) }).first();
			await expect(option).toBeVisible();
			await option.click();
		} else {
			await input.fill(String(value));
			// Tab from the last column of the last row adds a row: the cell of the last column is left by blur
			if (last) await input.blur();
			else await input.press("Tab");
		}
	}

	// value of a row field in the model
	row_value(table, idx, fieldname) {
		return this.page.evaluate(([t, i, f]) => (cur_frm.doc[t] || [])[i - 1]?.[f], [table, idx, fieldname]);
	}

	// ---------------------------------------------------------------- reports

	// a query report with filters; returns the rows the report shows
	async open_report(name, filters = {}) {
		await this.open_route(["query-report", name]);
		await this.page.waitForFunction((n) => window.frappe && frappe.query_report && frappe.query_report.report_name === n, name);
		for (const [key, value] of Object.entries(filters)) await this.page.evaluate(([k, v]) => frappe.query_report.set_filter_value(k, v), [key, value]);
		return this.report_rows();
	}

	async report_rows() {
		await this.page.waitForFunction(() => frappe.query_report && !frappe.query_report.is_loading && frappe.request.ajax_count === 0, null, { timeout: 60000 });
		return this.page.evaluate(() => JSON.parse(JSON.stringify(frappe.query_report.data || [])));
	}

	// ---------------------------------------------------------------- interface texts

	// visible text of the interface with Latin words (UI-008): the same rules as crawl.cjs
	english_words(scope = ACTIVE) {
		return this.page.evaluate(
			([sel, allowed]) => {
				const root = document.querySelector(sel) || document.body;
				// .bo-avatar — the initials of the user (data, not a text of the interface)
				const skip = "input,textarea,select,script,style,code,pre,.list-row-container,.result,.dt-scrollable,.grid-body,.static-area,.control-value,.like-disabled-input,.ql-editor,.frappe-control[data-fieldtype='Code'],.ace_editor,.bo-taskbar,.indicator-pill .ellipsis,.tooltip-content,.bo-avatar";
				const found = new Map();
				const add = (text, where) => {
					// the unique tag of the test data (E2E-…) and the name of the test user («Тестувальник E2E», the greeting of the
					// desktop) are not words of the interface
					const words = (text || "")
						.replace(/E2E-[A-Z0-9]+/g, "")
						.replace(/\bE2E\b/g, "")
						// a random tag of the test data has digits in it (Товар 8uewzu)
						.replace(/\b[A-Za-z0-9]*\d[A-Za-z0-9]*\b/g, "")
						.replace(/Europe\/Kyiv/g, "")
						.match(/[A-Za-z]+(?:['’\-][A-Za-z]+)*/g) || [];
					// one capital letter is a part of a term or a code, not a word: «Z-звіт», «P&L», «C_DOC»
					const bad = words.filter((w) => !allowed.includes(w) && !/^[A-Z]{2,}\d*$/.test(w) && !/^[A-Z]$/.test(w));
					if (bad.length && !found.has(text.trim().slice(0, 120))) found.set(text.trim().slice(0, 120), where);
				};
				const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
				for (let n = walker.nextNode(); n; n = walker.nextNode()) {
					const el = n.parentElement;
					if (!el || el.closest(skip) || !el.offsetParent) continue;
					add(n.textContent, el.tagName.toLowerCase() + (typeof el.className === "string" && el.className ? "." + el.className.split(" ")[0] : ""));
				}
				root.querySelectorAll("[placeholder]").forEach((el) => el.offsetParent && add(el.getAttribute("placeholder"), "placeholder"));
				return [...found.entries()].map(([text, where]) => `${where}: ${text}`);
			},
			[scope, ALLOWED_LATIN]
		);
	}
}

// Latin words that are not an untranslated interface: abbreviations, brands, units, formats (as in crawl.cjs)
const ALLOWED_LATIN = (
	"ID IBAN VIN PDF XML CSV XLSX HTML JSON URL API SQL UUID GUID QR IP SWIFT MFO МФО ПДВ OK Ok KB MB GB xlsx xls csv pdf xml json " +
	"BeeOne BeeOne Frappe Google Slack Telegram Viber WhatsApp Excel CRM KPI FIFO LIFO USD EUR UAH PLN GBP " +
	"e-mail E-mail email Email www http https Ctrl Shift Alt Enter Esc Tab Europe Kyiv Administrator Jinja git"
).split(" ");

function escape(text) {
	return text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

// key of the window of a route, as the shell builds it (windows.js route_key)
function route_key(route) {
	return route.join("/");
}

module.exports = { Desk, WIN, ACTIVE };

// ---------------------------------------------------------------- helpers added for sections 5, 6 (ZAK, SKL)

// «При зміні» of a field (a row column: "inventory.item" with the row number): the server handler
// beeone_app.core.api.field_changed, as beeone_app.forms.triggerFieldChange calls it, applied to the form model. Only for a
// scenario that goes on past a defect of the form that does not call it (see the BUG note in the test).
Desk.prototype.field_changed = async function (fieldname, idx = null) {
	// the call goes from the test (REST, the same user): a document without handlers must not put a server error into
	// the console of the page (UI-014 counts only the errors of the form itself)
	const doc = await this.page.evaluate(() => JSON.parse(JSON.stringify(cur_frm.doc)));
	const table = fieldname.includes(".") ? fieldname.split(".")[0] : null;
	const row_name = table ? ((doc[table] || [])[idx - 1] || {}).name : null;
	const call = (confirmed) => this.api.call("beeone_app.core.api.field_changed", { doc, fieldname, row_name, confirmed }).catch(() => null);
	let res = (await call([])) || {};
	// a question of the handler («Перезаповнити ціни?»): the answer «Так»
	if (res.need_confirmation || res.confirmation) res = (await call([(res.confirmation || res).key || "confirm"])) || {};
	if (!res.doc) return;
	// the answer goes into the objects of the form model (the rows are the objects of locals)
	await this.page.evaluate((answer) => {
		for (const [k, v] of Object.entries(answer)) {
			if (!Array.isArray(v)) {
				if (!["name", "doctype", "__islocal", "__unsaved", "docstatus"].includes(k)) cur_frm.doc[k] = v;
				continue;
			}
			cur_frm.doc[k] = v.map((x) => {
				const own = (cur_frm.doc[k] || []).find((y) => y.name === x.name) || (locals[x.doctype] || {})[x.name];
				return own ? Object.assign(own, x) : x;
			});
		}
		cur_frm.dirty();
		cur_frm.refresh_fields();
	}, res.doc);
	await this.idle();
};

// a command of the group «Створити на підставі» of the form: the new document opens in its own window
Desk.prototype.create_on_basis = async function (label, doctype) {
	// the command of the registry (frappe.boot.beeone_basis), kept for basis_rows; the source is the form of the active
	// window (its key Form/<doctype>/<name>), not cur_frm
	const [, source_doctype, ...rest] = (await this.active().getAttribute("data-key")).split("/");
	const source_name = rest.join("/");
	const entry = await this.page.evaluate(
		([d, l, t]) => ((list) => list.find((e) => __(e.label) === l && e.target === t) || list.find((e) => e.target === t))((frappe.boot.beeone_basis || {})[d] || []),
		[source_doctype, label, doctype]
	);
	this.basis = { source_doctype, source_name, entry };
	const head = this.active().locator(".page-head");
	await head.getByRole("button", { name: "Створити на підставі", exact: true }).filter({ visible: true }).first().click();
	await this.page.getByRole("menu").filter({ visible: true }).getByRole("button", { name: label, exact: true }).first().click();
	await expect(this.page.locator(`${ACTIVE}[data-key^="Form/${doctype}/new-"]`)).toBeVisible();
	await this.form_ready();
	return this.active();
};

// rows of the report a command opens (the shell opens a query report in a window): the report with these filters
Desk.prototype.report = async function (name, filters = {}) {
	await this.open_report(name, filters);
	await this.page.evaluate(() => { frappe.query_report.refresh(); }); // not awaited: the promise never settles when the server fails
	await this.page.waitForTimeout(300);
	return this.report_rows();
};

// after the change of a field the form must run its «При зміні» (docs: «Поведінка полів»): waits up to `timeout` for
// check() to be true; if the form did not run the handler, runs it (field_changed) and returns false, so that the
// scenario notes the defect (expect.soft … BUG) and goes on with the values the server handler gives
Desk.prototype.after_change = async function (fieldname, idx, check, timeout = 3000) {
	const done = () => expect.poll(check, { timeout, intervals: [200, 500] }).toBeTruthy().then(() => true, () => false);
	if (await done()) return true;
	await this.field_changed(fieldname, idx);
	return false;
};

// the button «Записати» of the form head (as a user clicks it): waits until the document is saved
Desk.prototype.write = async function () {
	await this.active().locator(".page-head").getByRole("button", { name: "Записати", exact: true }).filter({ visible: true }).first().click();
	await expect.poll(() => this.page.evaluate(() => !cur_frm.is_new() && !cur_frm.is_dirty()), { message: "документ записано" }).toBeTruthy();
	await this.idle();
	return this.value("name");
};

// after_change that remembers a missed «При зміні» in desk.missed ("inventory.item[1]"): the scenario ends with
// expect.soft(desk.missed, "BUG …").toEqual([])
Desk.prototype.change = async function (fieldname, idx, check) {
	if (!this.missed) this.missed = [];
	if (!(await this.after_change(fieldname, idx, check))) this.missed.push(idx ? `${fieldname}[${idx}]` : fieldname);
};

// makes a field of the form visible: goes through the tabs of the active window until the field shows
Desk.prototype.show_field = async function (name) {
	if (await this.field(name).isVisible().catch(() => false)) return this.field(name);
	const in_details = await this.page.evaluate((fn) => {
		if (window.cur_frm && window.beeone?.form?.spec) {
			const spec = beeone.form.spec(cur_frm);
			if ((spec.details?.fields || []).includes(fn)) {
				beeone.form.open_details(cur_frm);
				return true;
			}
		}
		return false;
	}, name);
	if (in_details) {
		await this.idle();
		const visible = await this.field(name).isVisible().catch(() => false);
		if (visible) return this.field(name);
		await this.close_details();
	}
	await this.close_details();
	const tabs = this.active().getByRole("tab").filter({ visible: true });
	for (let i = 0, n = await tabs.count(); i < n; i++) {
		await tabs.nth(i).click();
		if (await this.field(name).isVisible().catch(() => false)) return this.field(name);
	}
	throw new Error(`поле ${name} не знайдено на вкладках форми`);
};

// a row with these values put into the form model (frappe.model.add_child): only for a scenario that goes on past a
// defect of the form that does not fill the row itself (see the BUG note in the test); returns the row number
Desk.prototype.model_row = async function (table, values) {
	const idx = await this.page.evaluate(
		([t, v]) => {
			const df = cur_frm.fields_dict[t].df;
			// the empty row a new document starts with is filled first
			const empty = (cur_frm.doc[t] || []).find((x) => !x.item && !x.expense_item && !x.receipt && !x.asset);
			const row = empty || frappe.model.add_child(cur_frm.doc, df.options, t);
			Object.assign(row, v);
			cur_frm.dirty();
			cur_frm.refresh_field(t);
			return row.idx;
		},
		[table, values]
	);
	await this.idle();
	return idx;
};

// values put into the form model (header or a row): the same use as model_row
Desk.prototype.model_set = async function (values, table = null, idx = null) {
	await this.page.evaluate(
		([v, t, i]) => {
			const target = t ? cur_frm.doc[t][i - 1] : cur_frm.doc;
			Object.assign(target, v);
			cur_frm.dirty();
			cur_frm.refresh_fields();
		},
		[values, table, idx]
	);
	await this.idle();
};

// the rows of the last «Створити на підставі» as the server command gives them (frappe.beeone.basis.make_on_basis) —
// into the form model, when the new form has lost them (a defect of the form, see the BUG note in the test)
Desk.prototype.basis_rows = async function () {
	const { source_doctype, source_name, entry } = this.basis;
	const data = await this.api.call("frappe.beeone.basis.make_on_basis", { source_doctype, source_name, method: entry.method, target: entry.target });
	const tables = await this.page.evaluate(() => cur_frm.meta.fields.filter((df) => df.fieldtype === "Table").map((df) => df.fieldname));
	for (const t of tables) for (const row of data[t] || []) {
		const { name, parent, parentfield, parenttype, idx, doctype, __islocal, __unsaved, docstatus, ...values } = row;
		await this.model_row(t, values);
	}
	// the header of the basis too (the defaults of a new document may have replaced it)
	const skip = ["name", "doctype", "owner", "creation", "modified", "modified_by", "docstatus", "idx", "__islocal", "__unsaved", "posting_date", "posting_time"];
	await this.model_set(Object.fromEntries(Object.entries(data).filter(([k, v]) => !Array.isArray(v) && !skip.includes(k) && v !== null && v !== undefined)));
	return data;
};

// the empty rows of a table (Tab out of the last cell of the last row adds one) are removed, as the user deletes them
Desk.prototype.drop_empty_rows = async function (table) {
	await this.page.evaluate((t) => {
		const grid = cur_frm.fields_dict[t].grid;
		grid.grid_rows.filter((r) => !r.doc.item && !r.doc.expense_item && !r.doc.receipt).forEach((r) => r.remove());
		cur_frm.refresh_field(t);
	}, table);
	await this.idle();
};

// the button «Записати» that the server may refuse (a validation or a warning): { ok, text } — the answer of the server to the save:
// its messages and exception as one text. A form that refuses to save by itself gives the messages on the screen as `text`.
Desk.prototype.try_write = async function () {
	const answer = this.page.waitForResponse((r) => /frappe\.desk\.form\.save\.savedocs/.test(r.url()), { timeout: 8000 });
	answer.catch(() => {});
	await this.active().locator(".page-head").getByRole("button", { name: "Записати", exact: true }).filter({ visible: true }).first().click();
	const res = await answer.catch(() => null);
	if (!res) {
		const shown = await this.page.evaluate(() => [...document.querySelectorAll(".modal.show .modal-body, .bo-sheet, .alert-container .alert")].map((e) => e.innerText.replace(/\s+/g, " ").trim()));
		return { ok: false, text: shown.join(" | ") };
	}
	const body = await res.json().catch(() => ({}));
	const texts = [];
	for (const key of ["_server_messages", "exception"]) {
		if (!body[key]) continue;
		try {
			texts.push(...JSON.parse(body[key]).map((m) => JSON.parse(m).message));
		} catch (e) {
			texts.push(String(body[key]));
		}
	}
	await this.idle();
	return { ok: res.ok(), text: texts.join(" | ") };
};

// ---------------------------------------------------------------- helper added for section 3 (NOM, CIN)

// as `change`, for a field whose handler asks a question («Змінився вид цін. Перезаповнити ціни?»): when the form did not run
// the handler, the answer «Так» goes to the server handler (beeone_app.core.api.field_changed, confirmed ["confirm"]) and the
// field is noted in desk.missed
Desk.prototype.change_confirmed = async function (fieldname, idx, check) {
	if (!this.missed) this.missed = [];
	const confirm_btn = this.page.locator(".modal.show").getByRole("button", { name: "Так", exact: true });
	const done = () =>
		expect
			.poll(
				async () => {
					if (await confirm_btn.isVisible().catch(() => false)) await confirm_btn.click();
					return check();
				},
				{ timeout: 3000, intervals: [200, 500] }
			)
			.toBeTruthy()
			.then(
				() => true,
				() => false
			);
	if (await done()) return;
	this.missed.push(idx ? `${fieldname}[${idx}]` : fieldname);
	const doc = await this.page.evaluate(() => JSON.parse(JSON.stringify(cur_frm.doc)));
	const table = fieldname.includes(".") ? fieldname.split(".")[0] : null;
	const row_name = table ? ((doc[table] || [])[idx - 1] || {}).name : null;
	const res = (await this.api.call("beeone_app.core.api.field_changed", { doc, fieldname, row_name, confirmed: ["confirm"] }).catch(() => null)) || {};
	if (!res.doc) return;
	await this.page.evaluate((answer) => {
		for (const [k, v] of Object.entries(answer)) {
			if (!Array.isArray(v)) {
				if (!["name", "doctype", "__islocal", "__unsaved", "docstatus"].includes(k)) cur_frm.doc[k] = v;
				continue;
			}
			cur_frm.doc[k] = v.map((x) => {
				const own = (cur_frm.doc[k] || []).find((y) => y.name === x.name) || (locals[x.doctype] || {})[x.name];
				return own ? Object.assign(own, x) : x;
			});
		}
		cur_frm.dirty();
		cur_frm.refresh_fields();
	}, res.doc);
	await this.idle();
};
