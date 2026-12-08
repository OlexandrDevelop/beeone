// Розділ 0 «Оболонка й загальне» docs/тестування/сценарії-e2e.md (UI-001…UI-015).
const { test, expect, ENV } = require("../lib/fixtures");
const { DATA, refs, make_counterparty, make_counterparty_group, make_contract, make_customer_order } = require("../lib/data");

test.describe("UI-001 вхід", () => {
	test.use({ logged_in: false, ignore_console: [/401|UNAUTHORIZED|Traceback|AuthenticationError/] });

	test("UI-001 Вхід і вихід: логін/пароль, помилка при неправильному паролі, вихід", async ({ page, desk }) => {
		await test.step("неправильний пароль — помилка українською, лишаємось на сторінці входу", async () => {
			await desk.login_form(ENV.user, ENV.password + "-wrong");
			await expect(page.locator(".login-error-banner, .page-card-body [role=alert]").filter({ visible: true }).first()).toContainText(/Недійсні облікові дані|неправильн/i);
			await expect(page).toHaveURL(/\/login/);
		});
		await test.step("правильний пароль — робочий стіл", async () => {
			await desk.login_form();
			await page.waitForURL(/\/desk/);
			await desk.shell_ready();
			await expect(page.locator("#bo-rail")).toBeVisible();
		});
		await test.step("вихід — сторінка входу, робочий стіл без входу недоступний", async () => {
			await page.locator("#bo-rail [data-act='user'], #bo-rail .bo-avatar").first().click();
			await page.locator(".bo-menu-item[data-a='logout']").click();
			await page.locator(".modal.show").getByRole("button", { name: "Так", exact: true }).click();
			await page.waitForURL(/\/login/);
			await page.goto("/desk");
			await expect(page).toHaveURL(/\/login/);
		});
	});
});

test("UI-002 Робочий стіл: відкривається, віджети на місці, ліве меню темне в світлій темі", async ({ page, desk }) => {
	await desk.open();
	await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
	await expect(page.locator(".bo-desk-hello")).toBeVisible();
	// плитки розділів робочого столу ролі і панель віджетів
	await expect(page.locator(".bo-tiles .bo-tile").first()).toBeVisible();
	await expect(page.locator(".bo-widgets")).toBeVisible();
	await expect(page.locator(".bo-widgets-head")).toContainText("Віджети");
	// ліве меню розділів темне: світлість фону < 0.25, текст світлий
	const rail = await page.locator("#bo-rail").evaluate((el) => {
		const lum = (c) => {
			const [r, g, b] = c.match(/\d+(\.\d+)?/g).slice(0, 3).map(Number);
			return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
		};
		const label = el.querySelector(".bo-rail-label");
		return { bg: lum(getComputedStyle(el).backgroundColor), fg: lum(getComputedStyle(label).color) };
	});
	expect(rail.bg, "фон лівого меню").toBeLessThan(0.25);
	expect(rail.fg, "текст лівого меню").toBeGreaterThan(0.6);
});

test("UI-003 Меню розділів: кожен розділ відкривається, пункти ведуть на свої списки/звіти", async ({ page, desk, js_errors }) => {
	test.setTimeout(30 * 60 * 1000);
	await desk.open();
	const sections = await desk.sections();
	expect(sections.length).toBeGreaterThan(0);
	const wrong = [];
	for (const s of sections) {
		await test.step(`${s.label}`, async () => {
			const panel = await desk.open_section(s.id);
			await expect(panel.locator("#bo-fp-title")).toHaveText(s.label);
			await expect(panel.locator(".bo-fp-cmd")).toHaveCount(s.commands.length);
			for (const c of s.commands) {
				const before = js_errors.length;
				if (!(await panel.isVisible())) await desk.open_section(s.id);
				let got;
				if (DESKTOP.includes(c.target)) {
					// the desktop opens no window
					await desk.run_command(c.label, { window: false });
					got = (await page.locator(".bo-desk-hello").isVisible()) && (await desk.windows().count()) === 0 ? "робочий стіл" : "не робочий стіл";
					if (got !== "робочий стіл") wrong.push(`${s.label} › ${c.label}: ${got}`);
				} else {
					const win = await desk.run_command(c.label);
					got = await win.getAttribute("data-key");
					const title = (await win.locator(".bo-win-title").textContent()).trim();
					if (!expected_key(c).test(got) && title !== c.label) wrong.push(`${s.label} › ${c.label}: вікно ${got}, очікувано ${expected_key(c)}`);
				}
				if (js_errors.length > before) wrong.push(`${s.label} › ${c.label}: ${js_errors.slice(before).join("; ")}`);
				await desk.close_all();
			}
		});
	}
	expect(wrong, "пункти меню, що відкрили не своє вікно або дали помилки").toEqual([]);
});

// routes of the desktop itself (windows.js desktop_routes)
const DESKTOP = ["", "desk", "home", "workspaces", "beeone-desktop", "ua-home", "ut-home"];

// key of the window a command of the menu opens (windows.js route_key)
function expected_key(c) {
	const esc = (t) => String(t).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
	switch (c.type) {
		case "doctype": return new RegExp(`^List/${esc(c.target)}(/|$)`);
		case "tree": return new RegExp(`^Tree/${esc(c.target)}$`);
		case "single": return new RegExp(`^Form/${esc(c.target)}/${esc(c.target)}$`);
		case "report": return new RegExp(`^query-report/${esc(c.target)}$`);
		case "new": return new RegExp(`^Form/${esc(c.target)}/new`);
		default: return new RegExp(`^${esc(c.target)}(/|$)`);
	}
}

test("UI-004 Вікна: кожна форма у своєму вікні, перемикання через панель задач", async ({ page, desk, api }) => {
	const r = await refs(api);
	const forms = [["Organization", r.organization], ["Business Unit", r.warehouse], ["Cash Box", r.cash_box]];
	await desk.open();
	for (const [doctype, name] of forms) await desk.open_form(doctype, name);
	await expect(desk.windows()).toHaveCount(forms.length);
	await expect(desk.task_buttons()).toHaveCount(forms.length);
	await expect(page.locator(".bo-win.is-active")).toHaveCount(1);
	for (const [doctype, name] of forms) {
		await expect(desk.window(`Form/${doctype}/${name}`)).toHaveCount(1);
		await expect(desk.task_button(`Form/${doctype}/${name}`)).toHaveCount(1);
	}
	const titles = await desk.windows().locator(".bo-win-title").allTextContents();
	expect(new Set(titles).size, `заголовки вікон: ${titles}`).toBe(forms.length);
	// перемикання: кнопка вікна на панелі задач робить його активним, з його формою
	for (const [doctype, name] of forms) {
		const key = `Form/${doctype}/${name}`;
		await desk.task_button(key).click();
		await expect(desk.window(key)).toHaveClass(/is-active/);
		await expect(desk.task_button(key)).toHaveClass(/is-active/);
		await expect.poll(() => page.evaluate(() => frappe.get_route().join("/"))).toBe(key);
		// поточна форма — форма вибраного вікна (на неї діють Ctrl+S, Ctrl+P)
		await expect.poll(() => page.evaluate(() => [cur_frm.doctype, cur_frm.doc.name])).toEqual([doctype, name]);
	}
});

test("UI-005 Розгортання: одне вікно розгортає всі відкриті й нові, повернення — всі, стан після перезавантаження", async ({ page, desk, api }) => {
	const r = await refs(api);
	const keys = [`Form/Organization/${r.organization}`, `Form/Business Unit/${r.warehouse}`, `Form/Cash Box/${r.cash_box}`];
	// the shell saves the layout a second after a change: wait until the server has the expected states
	const saved = (max, n) =>
		expect.poll(async () => {
			const layout = (await api.call("frappe.beeone.shell.get_saved_layout")) || { windows: [] };
			return layout.windows.length === n && layout.windows.every((w) => (w.state === "maximized" || w.prev === "maximized") === max);
		}, { timeout: 15000 }).toBe(true);
	await desk.open();
	await desk.open_form("Organization", r.organization);
	await desk.open_form("Business Unit", r.warehouse);

	await test.step("розгортання одного вікна розгортає всі відкриті", async () => {
		await desk.window_button(desk.active(), "max");
		for (const key of keys.slice(0, 2)) await expect(desk.window(key)).toHaveClass(/is-max/);
		await saved(true, 2);
	});
	await test.step("нове вікно відкривається розгорнутим", async () => {
		await desk.open_form("Cash Box", r.cash_box);
		await expect(desk.window(keys[2])).toHaveClass(/is-max/);
		await saved(true, 3);
	});
	await test.step("після перезавантаження вікна розгорнуті", async () => {
		await page.reload();
		await desk.shell_ready();
		await expect(desk.windows()).toHaveCount(3);
		for (const key of keys) await expect(desk.window(key)).toHaveClass(/is-max/);
	});
	await test.step("повернення розміру одного вікна повертає всі", async () => {
		await desk.window_button(desk.active(), "max");
		for (const key of keys) await expect(desk.window(key)).not.toHaveClass(/is-max/);
		await saved(false, 3);
	});
	await test.step("після перезавантаження вікна не розгорнуті", async () => {
		await page.reload();
		await desk.shell_ready();
		await expect(desk.windows()).toHaveCount(3);
		for (const key of keys) await expect(desk.window(key)).not.toHaveClass(/is-max/);
	});
});

test("UI-006 Згортання, перетягування, зміна розміру, закриття вікон", async ({ page, desk, api }) => {
	const r = await refs(api);
	await desk.open();
	const win = await desk.open_form("Organization", r.organization);
	const key = await win.getAttribute("data-key");
	const box = () => desk.window(key).boundingBox();

	await test.step("згортання і повернення з панелі задач", async () => {
		await desk.window_button(desk.window(key), "min");
		await expect(desk.window(key)).toHaveClass(/is-min/);
		await expect(desk.task_button(key)).toHaveClass(/is-min/);
		await desk.task_button(key).click();
		await expect(desk.window(key)).not.toHaveClass(/is-min/);
		await expect(desk.window(key)).toHaveClass(/is-active/);
	});
	await test.step("перетягування за заголовок", async () => {
		const before = await box();
		const at = await desk.drag_point(desk.window(key));
		expect(at, "вільне місце заголовка вікна").not.toBeNull();
		await page.mouse.move(at.x, at.y);
		await page.mouse.down();
		await page.mouse.move(at.x + 80, at.y + 50, { steps: 8 });
		await page.mouse.up();
		await expect.poll(async () => Math.round((await box()).x - before.x)).toBeGreaterThanOrEqual(70);
		await expect.poll(async () => Math.round((await box()).y - before.y)).toBeGreaterThanOrEqual(40);
	});
	await test.step("зміна розміру за кут", async () => {
		const before = await box();
		const corner = await desk.window(key).locator(".bo-rz-se").boundingBox();
		await page.mouse.move(corner.x + corner.width / 2, corner.y + corner.height / 2);
		await page.mouse.down();
		await page.mouse.move(corner.x + corner.width / 2 + 100, corner.y + corner.height / 2 + 60, { steps: 8 });
		await page.mouse.up();
		await expect.poll(async () => Math.round((await box()).width - before.width)).toBeGreaterThanOrEqual(90);
		await expect.poll(async () => Math.round((await box()).height - before.height)).toBeGreaterThanOrEqual(50);
	});
	await test.step("закриття", async () => {
		await desk.window_button(desk.window(key), "close");
		await expect(desk.windows()).toHaveCount(0);
		await expect(desk.task_buttons()).toHaveCount(0);
	});
});

// UI-007: «Так» — зберегти й закрити, «Ні» — закрити без збереження, «Скасувати» — лишитися у формі (doc:19);
// кнопки шукаються за дією (data-s), підписи перевіряються на українську мову.
test("T-2761 «Головне»: кнопка згортає всі вікна й показує робочий стіл, без панелі; Win+D і кнопка панелі задач — перемикачі", async ({ page, desk, api }) => {
	const r = await refs(api);
	const keys = [`Form/Organization/${r.organization}`, `Form/Business Unit/${r.warehouse}`, `Form/Cash Box/${r.cash_box}`];
	const home = desk.rail_button("dashboard");
	const shown = () => page.locator(".bo-win:not(.is-min)");
	const on_desktop = async () => {
		await expect(shown()).toHaveCount(0);
		for (const key of keys) await expect(desk.window(key)).toHaveClass(/is-min/);
		await expect.poll(() => page.evaluate(() => frappe.get_route()[0])).toBe("beeone-desktop");
		await expect(page.locator("#bo-panel")).toBeHidden();
	};
	await desk.open();
	await desk.open_form("Organization", r.organization);
	await desk.open_form("Business Unit", r.warehouse);
	await desk.open_form("Cash Box", r.cash_box);
	await expect(shown()).toHaveCount(3);

	await test.step("«Головне» — перша кнопка лівої панелі, без панелі підпунктів", async () => {
		await expect(page.locator("#bo-rail-list .bo-rail-btn").first()).toHaveAttribute("data-section", "dashboard");
		await expect(home).toHaveAttribute("aria-label", "Головне");
		await expect(home).not.toHaveAttribute("aria-controls", /./);
	});
	await test.step("клік по «Головне» закриває відкриту панель розділу й згортає всі вікна", async () => {
		await desk.open_section("sales");
		await home.click();
		await on_desktop();
		await page.screenshot({ path: test.info().outputPath("t2761-home-desktop.png") });
	});
	await test.step("повторний клік вікна не відновлює", async () => {
		await home.click();
		await page.waitForTimeout(500);
		await on_desktop();
	});
	await test.step("Win+D (Alt D) після «Головне» повертає вікна, ще раз — згортає", async () => {
		await page.keyboard.press("Alt+KeyD");
		await expect(shown()).toHaveCount(3);
		await page.keyboard.press("Alt+KeyD");
		await expect(shown()).toHaveCount(0);
	});
	await test.step("кнопка робочого столу на панелі задач — перемикач, як раніше", async () => {
		await page.locator('#bo-task [data-act="desktop"]').click();
		await expect(shown()).toHaveCount(3);
		await page.screenshot({ path: test.info().outputPath("t2761-taskbar-restore.png") });
		await page.locator('#bo-task [data-act="desktop"]').click();
		await expect(shown()).toHaveCount(0);
	});
	await test.step("«Монітор керівника» і «Календар подій» — у розділах і в пошуку", async () => {
		const found = await page.evaluate(() =>
			beeone.shell.sections.flatMap((s) => s.commands.filter((c) => ["manager-dashboard", "event_calendar"].includes(c.target)).map((c) => `${s.id}:${c.target}`))
		);
		expect(found.sort()).toEqual(["analytics:manager-dashboard", "sales:event_calendar"]);
		await page.keyboard.press("Control+KeyK");
		await page.locator(".bo-ks input").fill("Монітор керівника");
		await expect(page.locator(".bo-ks-list")).toContainText("Монітор керівника");
		await page.locator(".bo-ks input").fill("Календар подій");
		await expect(page.locator(".bo-ks-list")).toContainText("Календар подій і завдань");
		await page.keyboard.press("Escape");
	});
});

test("UI-007 Діалог «Зберегти зміни?» при закритті зміненої форми: текст українською, Так/Ні/Скасувати працюють", async ({ page, desk, api, tag }) => {
	const unit = await api.insert({ doctype: "Business Unit", title: `Підрозділ ${tag}`, unit_type: "department" });
	const key = `Form/Business Unit/${unit.name}`;
	const dialog = page.locator(".bo-sheet");
	const change = async (title) => {
		await desk.open_form("Business Unit", unit.name);
		await desk.fill("title", title);
		await expect(desk.task_button(key).locator(".bo-task-dirty")).toBeVisible();
		await desk.window_button(desk.window(key), "close");
		await expect(dialog).toBeVisible();
	};
	await desk.open();

	await test.step("текст діалогу українською", async () => {
		await change(`Підрозділ ${tag} змінений`);
		await expect(dialog.locator("h3")).toHaveText("Зберегти зміни?");
		await expect(dialog.locator(".bo-dialog-body")).toContainText("зміни");
		expect(await desk.english_words(".bo-sheet")).toEqual([]);
		const labels = (await dialog.locator("[data-s]").allTextContents()).map((t) => t.trim());
		expect(labels).toHaveLength(3);
		for (const l of labels) expect(l, "підпис кнопки українською").toMatch(/^[А-ЯІЇЄҐа-яіїєґ' ]+$/);
	});
	await test.step("«Скасувати» — форма лишається відкритою зі змінами", async () => {
		await dialog.locator("[data-s='cancel']").click();
		await expect(dialog).toBeHidden();
		await expect(desk.window(key)).toBeVisible();
		await expect.poll(() => desk.value("title")).toBe(`Підрозділ ${tag} змінений`);
	});
	await test.step("«Ні» — вікно закрите, зміни не записані", async () => {
		await desk.window_button(desk.window(key), "close");
		await dialog.locator("[data-s='drop']").click();
		await expect(desk.window(key)).toHaveCount(0);
		expect((await api.get_doc("Business Unit", unit.name)).title).toBe(`Підрозділ ${tag}`);
	});
	await test.step("«Так» — зміни записані, вікно закрите", async () => {
		await change(`Підрозділ ${tag} збережений`);
		await dialog.locator("[data-s='save']").click();
		await expect(desk.window(key)).toHaveCount(0);
		await expect.poll(async () => (await api.get_doc("Business Unit", unit.name)).title).toBe(`Підрозділ ${tag} збережений`);
	});
});

test("UI-008 Відсутність англійських слів: обхід усіх списків і форм", async ({ desk }) => {
	test.setTimeout(60 * 60 * 1000);
	await desk.open();
	const found = [];
	const look = async (where) => {
		for (const w of await desk.english_words()) found.push(`${where} — ${w}`);
		await desk.close_all();
	};
	expect(await desk.english_words("body"), "робочий стіл").toEqual([]);
	for (const s of await desk.sections()) {
		await test.step(s.label, async () => {
			for (const c of s.commands) {
				if (DESKTOP.includes(c.target)) continue;
				await desk.open_section(s.id);
				await desk.run_command(c.label);
				await look(`${s.label} › ${c.label}`);
				if (c.type === "doctype") {
					await desk.new_doc(c.target);
					await look(`${s.label} › ${c.label} — нова форма`);
				}
			}
		});
	}
	expect(found, "неперекладені рядки інтерфейсу").toEqual([]);
});

test("UI-009 Порожні списки: текст «Немає записів…» українською, кнопка створення", async ({ page, desk, tag }) => {
	await desk.open();
	// список документів і ієрархічний довідник
	for (const doctype of ["Customer Order", "Counterparty"]) {
		await test.step(doctype, async () => {
			const list = await desk.open_list(doctype);
			if (doctype === "Customer Order") {
				await page.evaluate((t) => void cur_list.filter_area.add([[cur_list.doctype, "comment", "like", `NO_MATCH_${t}`]]), tag);
				await desk.idle();
			} else {
				await desk.list_filter("counterparty_name", `Немає такого ${tag}`);
			}
			await expect(desk.list_rows()).toHaveCount(0);
			const empty = list.locator(".no-result").filter({ visible: true });
			// текст порожнього списку українською («Немає записів…», «… не знайдено»), без англійських слів
			await expect(empty).toContainText(/Немає записів|не знайдено/i);
			expect(await desk.english_words(".bo-win.is-active .no-result")).toEqual([]);
			const create = empty.getByRole("button").filter({ hasText: /Створити|Додати/ }).filter({ visible: true }).first();
			await expect(create).toBeVisible();
			await create.click();
			await desk.form_ready();
			await expect.poll(() => page.evaluate(() => [cur_frm.doctype, cur_frm.is_new()])).toEqual([doctype, 1]);
			await desk.close_all();
		});
	}
});

test("UI-010 Пошук і фільтри в списку: за назвою/кодом, за періодом і полями, збереження фільтра", async ({ page, desk, api, tag }) => {
	const alpha = await make_counterparty(api, `${tag} Альфа`);
	const beta = await make_counterparty(api, `${tag} Бета`);
	await desk.open();

	await test.step("пошук за назвою", async () => {
		await desk.open_list("Counterparty");
		await desk.list_filter("counterparty_name", `${tag} Альфа`);
		await expect(desk.list_rows()).toHaveCount(1);
		await expect(desk.list_rows().first()).toContainText(alpha.counterparty_name);
		await desk.list_filter("counterparty_name", tag);
		await expect(desk.list_rows()).toHaveCount(2);
	});
	await test.step("пошук за кодом", async () => {
		await desk.list_filter("counterparty_name", "");
		await page.evaluate((name) => void cur_list.filter_area.add([["Counterparty", "name", "=", name]]), beta.name);
		await desk.idle();
		await expect(desk.list_rows()).toHaveCount(1);
		await expect(desk.list_rows().first()).toContainText(beta.counterparty_name);
		await page.evaluate(() => void cur_list.filter_area.remove("name"));
		await desk.idle();
	});
	await test.step("фільтр зберігається після закриття і повторного відкриття списку", async () => {
		await desk.list_filter("counterparty_name", `${tag} Бета`);
		await desk.close_all();
		await desk.open_list("Counterparty", { clear: false });
		await expect(desk.active().locator(`.standard-filter-section [data-fieldname="counterparty_name"] input`).filter({ visible: true })).toHaveValue(new RegExp(`${tag} Бета`));
		await expect(desk.list_rows()).toHaveCount(1);
		await desk.list_filter("counterparty_name", "");
	});
	await test.step("фільтр за періодом і полем документа", async () => {
		const r = await refs(api);
		const contract = await make_contract(api, alpha.name, r.organization);
		const base = { doctype: "Customer Order", counterparty: alpha.name, contract: contract.name, organization: r.organization, department: r.department, order_state: r.customer_order_state, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable", comment: `Відбір ${tag}` };
		const january = await api.insert({ ...base, posting_date: "2026-01-15" });
		await api.insert({ ...base, posting_date: "2026-02-15" });
		await desk.close_all();
		await desk.open_list("Customer Order");
		expect(await page.evaluate(() => cur_list.doctype)).toBe("Customer Order");
		// відбори списку: поле документа (коментар), далі період — дата документа між 01.01 і 31.01
		// (відбір за контрагентом — у наступному кроці: поле-посилання над списком зависає, див. BUG)
		await page.evaluate((t) => void cur_list.filter_area.add([[cur_list.doctype, "comment", "like", `%${t}%`]]), tag);
		await desk.idle();
		await expect(desk.list_rows()).toHaveCount(2);
		await page.evaluate(() => void cur_list.filter_area.add([[cur_list.doctype, "posting_date", "between", ["2026-01-01", "2026-01-31"]]]));
		await desk.idle();
		await expect(desk.list_rows()).toHaveCount(1);
		await expect(desk.list_rows().first()).toContainText(january.name);
	});
	await test.step("відбір за полем-посиланням над списком", async () => {
		await desk.close_all();
		await desk.open_list("Customer Order");
		await desk.list_filter_link("counterparty", alpha.counterparty_name);
		await expect(desk.list_rows(), "відбір за контрагентом").toHaveCount(2);
	});
});

test("UI-011 Табличні частини: редагування в комірках, додавання/видалення/копіювання рядка, усі рядки без сторінок", async ({ page, desk, api, tag }) => {
	const ROWS = 60; // більше за сторінку таблиці Frappe (50 рядків)
	const { order, item } = await make_customer_order(api, tag, { rows: ROWS });
	await desk.open();
	await desk.open_form("Customer Order", order.name);
	await desk.show_field("inventory");

	await test.step("усі рядки видно без сторінок", async () => {
		await expect(desk.rows("inventory")).toHaveCount(ROWS);
		await expect(desk.grid("inventory").locator(".grid-pagination, .grid-footer .page-number").filter({ visible: true })).toHaveCount(0);
	});
	await test.step("рядок редагується в комірці, без вікна рядка", async () => {
		await desk.fill_cell("inventory", 2, "qty", 5);
		await expect(page.locator(".grid-row-open, .form-in-grid").filter({ visible: true })).toHaveCount(0);
		await expect.poll(() => desk.row_value("inventory", 2, "qty")).toBe(5);
	});
	await test.step("додавання рядка і заповнення номенклатури в комірці", async () => {
		const idx = await desk.add_row("inventory");
		await desk.fill_cell("inventory", idx, "item", item.item_name, { link: true });
		await expect.poll(() => desk.row_value("inventory", idx, "item")).toBe(item.name);
		await expect(page.locator(".grid-row-open, .form-in-grid").filter({ visible: true })).toHaveCount(0);
	});
	await test.step("копіювання рядка", async () => {
		const before = await desk.rows("inventory").count();
		const source = await page.evaluate(() => ({ ...cur_frm.doc.inventory[1] }));
		const names = await page.evaluate(() => cur_frm.doc.inventory.map((r) => r.name));
		// поточний рядок — рядок, у комірці якого курсор; F9 — клавіша команди «Скопіювати»
		await desk.cell("inventory", 2, "qty").click();
		await page.keyboard.press("F9");
		await expect(desk.rows("inventory")).toHaveCount(before + 1);
		// копія — новий рядок з тими самими номенклатурою, кількістю, одиницею і ціною
		await expect
			.poll(() => page.evaluate((old) => (({ item, qty, uom, price }) => [item, qty, uom, price])(cur_frm.doc.inventory.find((r) => !old.includes(r.name)) || {}), names), { message: "копія рядка 2 — ті самі номенклатура, кількість, одиниця, ціна" })
			.toEqual([source.item, source.qty, source.uom, source.price]);
	});
	await test.step("видалення рядка", async () => {
		const before = await desk.rows("inventory").count();
		const first = await desk.row_value("inventory", 1, "name");
		// «Видалити рядок» видаляє відмічені рядки (позначка зліва від рядка)
		await desk.row("inventory", 1).locator(".grid-row-check").check();
		await desk.table_command("Видалити рядок").click();
		await expect(desk.rows("inventory")).toHaveCount(before - 1);
		expect(await page.evaluate(() => cur_frm.doc.inventory.map((r) => r.name))).not.toContain(first);
	});
});

test("UI-012 Вибір з довідника в полі: з ієрархії, швидкий пошук, створення нового елемента з поля", async ({ page, desk, api, tag }) => {
	const group = await make_counterparty_group(api, tag);
	const child = await make_counterparty(api, `${tag} У групі`, { parent_counterparty: group.name });
	const quick = await make_counterparty(api, `${tag} Швидкий`);
	await desk.open();
	await desk.new_doc("Customer Order");

	await test.step("швидкий пошук", async () => {
		await desk.fill_link("counterparty", quick.counterparty_name);
		await expect.poll(() => desk.value("counterparty")).toBe(quick.name);
	});
	await test.step("вибір з ієрархії", async () => {
		await desk.forget_list_filters("Counterparty");
		// «Вибрати зі списку» відкриває довідник у режимі вибору у своєму вікні: група в дереві, елемент у групі
		const form = await desk.active().getAttribute("data-key");
		await desk.field("counterparty").locator(".btn-link-select").click();
		const picker = page.locator(`.bo-win.is-active[data-key^="List/Counterparty/"]`);
		await expect(picker).toBeVisible();
		await desk.idle();
		await picker.locator(".group-tree-label", { hasText: group.counterparty_name }).click();
		await desk.idle();
		await expect.soft(desk.list_rows(picker), "у групі — лише її елемент").toHaveCount(1);
		const row = desk.list_rows(picker).filter({ hasText: child.counterparty_name });
		if (!(await row.count())) await desk.list_filter("counterparty_name", child.counterparty_name, picker);
		await row.first().locator(".list-subject, .list-row-col").first().click();
		await expect(desk.window(form)).toHaveClass(/is-active/);
		await expect.poll(() => desk.value("counterparty")).toBe(child.name);
	});
	await test.step("створення нового елемента з поля", async () => {
		const order = await desk.active().getAttribute("data-key");
		const name = `Контрагент ${tag} Новий`;
		const input = desk.input("counterparty");
		await input.click();
		await input.fill("");
		await input.pressSequentially(name, { delay: 20 });
		await page.locator("[role=listbox] [role=option]").filter({ visible: true }).filter({ hasText: /Створити/ }).first().click();
		// нова форма контрагента у своєму вікні
		await expect(page.locator('.bo-win.is-active[data-key^="Form/Counterparty/new-"]')).toBeVisible();
		await desk.form_ready();
		expect.soft(await desk.value("counterparty_name"), "введена назва — у полі «Найменування»").toBe(name);
		if (!(await desk.value("counterparty_name"))) await desk.fill("counterparty_name", name);
		await desk.save_and_close();
		await expect(desk.window(order)).toHaveClass(/is-active/);
		await expect.poll(async () => (await api.list("Counterparty", { filters: { counterparty_name: name } })).length).toBe(1);
		const created = (await api.list("Counterparty", { filters: { counterparty_name: name } }))[0].name;
		await expect.poll(() => page.evaluate(() => cur_frm.doctype === "Customer Order" && cur_frm.doc.counterparty)).toBe(created);
	});
});

test("UI-013 Друк: друкована форма документа відкривається, PDF формується", async ({ page, desk, api, tag }) => {
	const { order } = await make_customer_order(api, tag);
	await desk.open();
	await desk.open_form("Customer Order", order.name);
	await page.keyboard.press("Control+p");
	const menuItem = page.locator('.bo-pop[role="menu"] .bo-menu-item, menu button').first();
	if (await menuItem.waitFor({ state: "visible", timeout: 5000 }).then(() => true).catch(() => false)) {
		const target = page.locator('.bo-pop[role="menu"] .bo-menu-item').filter({ hasText: /Замовлення покупця/ }).first();
		if (await target.count()) await target.click();
		else await menuItem.click();
	}
	const view = desk.active();
	await expect(view).toHaveAttribute("data-key", new RegExp(`^print/Customer Order/${order.name}`));
	// друкована форма — у кадрі перегляду
	const sheet = view.frameLocator("iframe").first().locator("body");
	await expect(sheet).toContainText(order.name);
	await expect(sheet).toContainText(DATA.organization);
	// PDF: кнопка «PDF» відкриває файл у новій вкладці
	// (Chromium без вікна завантажує PDF як файл: адресу беремо із запиту вкладки)
	const [request] = await Promise.all([
		page.context().waitForEvent("request", { predicate: (r) => r.url().includes("download_pdf"), timeout: 60000 }),
		view.getByRole("button", { name: "PDF", exact: true }).filter({ visible: true }).first().click(),
	]);
	const res = await page.request.get(request.url(), { timeout: 90000 });
	const body = await res.body();
	expect(res.status(), `PDF ${request.url()}: ${res.status()} ${res.status() >= 400 ? server_error(body) : ""}`).toBe(200);
	expect(res.headers()["content-type"]).toContain("application/pdf");
	expect(body.subarray(0, 4).toString()).toBe("%PDF");
	for (const p of page.context().pages()) if (p !== page) await p.close();
});

// the exception of a failed server page (Frappe shows it under «Показати помилку»)
function server_error(body) {
	const text = body.toString();
	const m = text.match(/(\w+(?:Error|Exception)[^<\n]*)/g);
	return m ? m[m.length - 1].slice(0, 300) : "";
}

test("UI-014 Помилки в консолі браузера: типовий шлях користувача без JS-помилок", async ({ page, desk, api, tag, js_errors }) => {
	const { order } = await make_customer_order(api, tag, { qty: 2, price: 150 });
	await desk.open();
	await test.step("панелі всіх розділів", async () => {
		for (const s of await desk.sections()) await desk.open_section(s.id);
		await page.keyboard.press("Escape");
	});
	await test.step("списки і нова форма з меню", async () => {
		await desk.menu("sales", "Замовлення покупців");
		await desk.new_doc("Customer Order");
		await desk.menu("supply_chain", "Замовлення постачальникам");
		await desk.open_list("Counterparty");
		await desk.open_list("Item");
		await desk.close_all();
	});
	await test.step("проведення документа у формі", async () => {
		await desk.open_form("Customer Order", order.name);
		await desk.post();
		expect((await api.get_doc("Customer Order", order.name)).docstatus).toBe(1);
	});
	await test.step("звіт «Документи продажу» показує проведений документ", async () => {
		const rows = await desk.open_report("Sales Documents Journal");
		const row = rows.find((r) => r.name === order.name);
		expect(row, `рядок ${order.name} у звіті`).toBeTruthy();
		expect(row.docstatus).toBe(1);
	});
	// JS-помилки перевіряє фікстура js_errors після кожного сценарію; тут — явно для цього шляху
	expect(js_errors).toEqual([]);
});

test.describe("UI-015 мобільна ширина", () => {
	test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

	test("UI-015 Мобільна ширина: основні форми читаються на 390 px", async ({ page, desk, api, tag }) => {
		const { order, counterparty } = await make_customer_order(api, tag);
		await desk.open();
		const screens = [
			["список замовлень", () => desk.open_list("Customer Order")],
			["замовлення покупця", () => desk.open_form("Customer Order", order.name)],
			["нове замовлення", () => desk.new_doc("Customer Order")],
			["контрагент", () => desk.open_form("Counterparty", counterparty.name)],
		];
		for (const [label, open] of screens) {
			await test.step(label, async () => {
				await open();
				await expect(desk.active()).toBeVisible();
				const shot = test.info().outputPath(`390px-${label.replace(/\s+/g, "-")}.png`);
				await page.screenshot({ path: shot });
				await test.info().attach(`390px — ${label}`, { path: shot, contentType: "image/png" });
				const { bad, checked } = await page.evaluate(() => {
					const out = [];
					let checked = 0;
					const W = document.documentElement.clientWidth;
					if (document.documentElement.scrollWidth > W + 1) out.push(`сторінка ширша за екран: ${document.documentElement.scrollWidth}px`);
					const win = document.querySelector(".bo-win.is-active");
					const sel = ".bo-win.is-active .frappe-control input:not([type=checkbox]), .bo-win.is-active .frappe-control select, .bo-win.is-active .control-label, .bo-win.is-active .list-row-container";
					for (const el of win ? win.querySelectorAll(sel) : []) {
						const r = el.getBoundingClientRect();
						if (!r.width || !el.offsetParent) continue;
						checked++;
						if (r.left < -1 || r.right > W + 1) out.push(`${el.tagName.toLowerCase()} ${el.textContent.trim().slice(0, 30) || el.getAttribute("data-fieldname")}: ${Math.round(r.left)}…${Math.round(r.right)}`);
						const fs = parseFloat(getComputedStyle(el).fontSize);
						if (fs < 12) out.push(`${el.tagName.toLowerCase()} ${el.textContent.trim().slice(0, 30)}: шрифт ${fs}px`);
					}
					// будь-який видимий текст вікна, обрізаний краєм екрана (крім смуг із прокруткою, напр. вкладок)
					const scrolls = (el) => {
						for (let x = el.parentElement; x && x !== win; x = x.parentElement) {
							const o = getComputedStyle(x).overflowX;
							if ((o === "auto" || o === "scroll") && x.scrollWidth > x.clientWidth) return true;
						}
						return false;
					};
					const walker = win ? document.createTreeWalker(win, NodeFilter.SHOW_TEXT) : null;
					for (let n = walker && walker.nextNode(); n; n = walker.nextNode()) {
						const el = n.parentElement;
						if (!n.textContent.trim() || !el.offsetParent || getComputedStyle(el).visibility === "hidden") continue;
						const range = document.createRange();
						range.selectNodeContents(n);
						const box = range.getBoundingClientRect();
						if (!box.width) continue;
						// text shortened with «…» (text-overflow: ellipsis) is shown up to its box: that box counts
						const r = { left: box.left, right: box.right };
						for (let x = el; x && x !== win; x = x.parentElement) {
							const st = getComputedStyle(x);
							if (st.textOverflow === "ellipsis" && st.overflowX !== "visible") {
								const c = x.getBoundingClientRect();
								r.left = Math.max(r.left, c.left);
								r.right = Math.min(r.right, c.right);
								break;
							}
						}
						if (r.right <= r.left) continue;
						if ((r.right > W + 1 || r.left < -1) && !scrolls(el)) out.push(`текст «${n.textContent.trim().slice(0, 30)}» за краєм екрана: ${Math.round(r.left)}…${Math.round(r.right)}`);
					}
					return { bad: [...new Set(out)].slice(0, 20), checked };
				});
				expect(checked, `${label}: перевірено полів і рядків`).toBeGreaterThan(3);
				expect(bad, `${label}: елементи за межами 390 px або дрібний шрифт`).toEqual([]);
				await desk.close_all();
			});
		}
	});
});
