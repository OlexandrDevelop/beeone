// Розділ 1 «Компанія і налаштування» docs/тестування/сценарії-e2e.md (KOM-01…KOM-11).
// Очікування — з docs/компанія (організації.md, облікова-політика.md, структурні-одиниці.md, налаштування-обліку.md, константи.md,
// курси-валют.md, завантаження-курсів-валют.md, користувачі.md, налаштування-користувачів.md, нумерація.md,
// введення-початкових-залишків.md, додаткові-реквізити.md, види-додаткових-реквізитів.md, монітор-керівника.md).
// Дані — через API з унікальним tag; налаштування обліку змінює Administrator і наприкінці повертає, як було.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs, edrpou, rnokpp, today, make_organization, drop_organization, make_counterparty: make_cp } = require("../lib/data");
const S = require("../lib/sales");
const M = require("../lib/money");

const unique_edrpou = () => edrpou(1000000 + Math.floor(Math.random() * 1999999));
const unique_rnokpp = () => rnokpp(100000000 + Math.floor(Math.random() * 800000000));

// options of HiveFirm Settings put by Administrator for `body`; every option goes back on its own (a refused one does not keep the others)
async function with_settings(admin, values, body) {
	const old = Object.fromEntries(Object.keys(values).map((k) => [k, null]));
	const settings = await admin.get_doc("HiveFirm Settings", "HiveFirm Settings");
	for (const k of Object.keys(values)) old[k] = settings[k];
	try {
		for (const [k, v] of Object.entries(values)) await admin.update("HiveFirm Settings", "HiveFirm Settings", { [k]: v });
		return await body();
	} finally {
		for (const [k, v] of Object.entries(old)) await admin.update("HiveFirm Settings", "HiveFirm Settings", { [k]: v }).catch(() => {});
	}
}

// the shell is loaded again: the settings of the site come with the page (frappe.boot), a change of them is seen after a new load
async function page_reload(desk) {
	await desk.page.reload();
	await desk.open();
	await desk.close_all();
}

// the visibility of header fields and of a column of the table of a new Customer Order
async function order_form_state(desk, columns = ["item_variant"]) {
	await page_reload(desk);
	await desk.new_doc("Customer Order");
	const header = {};
	// the form opens on the tab the user left last: the field is looked for on every tab
	for (const f of ["organization", "currency", "exchange_rate"]) header[f] = await desk.show_field(f).then(() => true, () => false);
	await desk.select_tab("Товари, послуги");
	const grid = {};
	for (const c of columns) grid[c] = (await desk.grid("inventory").locator(`.grid-heading-row [data-fieldname="${c}"]`).filter({ visible: true }).count()) > 0;
	return { header, grid };
}

test("KOM-05 Налаштування обліку: увімкнення/вимкнення опцій (кілька організацій, валюти, характеристики) змінює видимість полів", async ({ page, desk, api, admin, tag }) => {
	// BUG KOM-05-1: форма замовлення покупця не змінює видимість полів «Організація», «Валюта», «Курс» і колонки «Характеристика» за опціями —
	// docs/тестування/дефекти/KOM-05-1.md
	test.fail(true, "BUG KOM-05-1");
	const orgs = await admin.list("Organization", { fields: ["name"] });
	await desk.open();
	await test.step("опції вимкнені: поля організації, валюти й курсу та колонка «Характеристика» в документі приховані", async () => {
		const state = await order_form_state(desk);
		expect.soft(state.header.organization, "поле «Організація» (опція «кілька організацій» вимкнена) — BUG KOM-05-1").toBe(false);
		expect.soft(state.header.currency, "поле «Валюта» (опція «облік у валютах» вимкнена) — BUG KOM-05-1").toBe(false);
		expect.soft(state.header.exchange_rate, "поле «Курс» — BUG KOM-05-1").toBe(false);
		expect.soft(state.grid.item_variant, "колонка «Характеристика» (опція «характеристики» вимкнена) — BUG KOM-05-1").toBe(false);
	});
	await test.step("увімкнено «Облік у валютах» і «Характеристики номенклатури»: поля валюти, курсу й колонка «Характеристика» з'являються", async () => {
		const state = await with_settings(admin, { use_multi_currency: 1, use_item_variants: 1 }, () => order_form_state(desk));
		expect(state.header.currency, "поле «Валюта»").toBe(true);
		expect(state.header.exchange_rate, "поле «Курс»").toBe(true);
		expect.soft(state.grid.item_variant, "колонка «Характеристика» — BUG KOM-05-1").toBe(true);
	});
	await test.step("«Облік за кількома організаціями»: увімкнення показує поле «Організація»; вимкнення заборонене, поки в базі більше однієї організації", async () => {
		if (orgs.length !== 1) {
			test.info().annotations.push({ type: "note", description: `на сайті ${orgs.length} організацій: опцію не вмикаємо, щоб не залишити її ввімкненою` });
			return;
		}
		let second;
		try {
			await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_multiple_organizations: 1 });
			const state = await order_form_state(desk);
			expect(state.header.organization, "поле «Організація» при ввімкненій опції").toBe(true);
			second = await make_organization(admin, tag);
			const refused = await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_multiple_organizations: 0 }).catch((e) => e.message);
			expect(typeof refused === "string" ? refused : "вимкнено", "вимкнення при двох організаціях").toContain("Вимкнути облік за кількома організаціями неможливо: у базі 2 організацій. Залиште одну");
		} finally {
			if (second) await drop_organization(admin, second.name);
			await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_multiple_organizations: 0 });
		}
	});
	await test.step("налаштування змінює лише Адміністратор: менеджер з продажу отримує відмову", async () => {
		const manager = await S.user_with_roles(admin, `e2e-set-${tag.toLowerCase()}@hivefirm.test`, ["Менеджер з продажу"]);
		const res = await manager.update("HiveFirm Settings", "HiveFirm Settings", { use_item_variants: 1 }).catch((e) => e.status);
		expect(res, "зміна налаштувань обліку не-адміністратором").toBe(403);
		expect((await admin.get_doc("HiveFirm Settings", "HiveFirm Settings")).use_item_variants, "налаштування не змінено").toBe(0);
	});
});

test.describe("KOM-01", () => {
	test.use({ ignore_console: [/ЄДРПОУ|Некоректна адреса|уже існує/] });

	test("KOM-01 Організація ТОВ: створення з ЄДРПОУ, адресою, банківським рахунком, касою", async ({ page, desk, api, admin, tag }) => {
		// BUG KOM-01-1: повне найменування не підставляється з найменування (docs: організації.md «Найменування» → «При зміні») — docs/тестування/дефекти/KOM-01-1.md
		test.fail(true, "BUG KOM-01-1");
		test.fail(true, "BUG KOM-01-2");
		const code = unique_edrpou();
		const title = `ТОВ ${tag}`;
		let org;
		await desk.open();
		try {
			await test.step("нова організація: вид «Юридична особа» за замовчуванням, повне найменування підставляється з найменування", async () => {
				await desk.new_form("Organization");
				expect(await desk.value("legal_entity_kind")).toBe("legal_entity");
				await desk.fill("title", title);
				expect.soft(await desk.value("full_name"), "повне найменування = найменування (docs: організації.md, «Найменування» → «При зміні») — BUG KOM-01-1").toBe(title);
				await desk.fill("full_name", `Товариство з обмеженою відповідальністю «${tag}»`);
			});
			await test.step("форма: ЄДРПОУ й адреса заповнено — запис організації в формі проходить, код присвоюється автоматично", async () => {
				await desk.fill("legal_address", "м. Київ, вул. Хрещатик, 1");
				await desk.fill("edrpou", code);
				await desk.fill("email", "info@example.com");
				const saved = await desk.try_write();
				// BUG KOM-01-2: форма вимагає заповнити «Код» (поле лише для читання, присвоюється автоматично) — запис організації з форми неможливий — docs/тестування/дефекти/KOM-01-2.md
				expect.soft(saved.ok, `запис організації з форми: ${saved.text} — BUG KOM-01-2`).toBeTruthy();
				if (saved.ok) org = await api.get_doc("Organization", await desk.value("name"));
				else await S.close_messages(page);
			});
			await test.step("перевірки сервера: без ЄДРПОУ, без адреси, з неправильним ЄДРПОУ запис відхиляється; код присвоюється автоматично", async () => {
				const base = { doctype: "Organization", title, full_name: `Товариство з обмеженою відповідальністю «${tag}»`, legal_entity_kind: "legal_entity" };
				expect(await admin.insert({ ...base, legal_address: "м. Київ" }).catch((e) => e.message), "без ЄДРПОУ").toContain("Не заповнено поле „Код ЄДРПОУ“");
				expect(await admin.insert({ ...base, edrpou: code }).catch((e) => e.message), "без юридичної адреси").toContain("Не заповнено поле „Юридична адреса“");
				const bad = code.slice(0, 7) + ((+code[7] + 1) % 10);
				expect(await admin.insert({ ...base, legal_address: "м. Київ", edrpou: bad }).catch((e) => e.message), "неправильна контрольна цифра").toContain(`Код ЄДРПОУ „${bad}“ не пройшов перевірку контрольної цифри`);
				if (!org) org = await admin.insert({ ...base, legal_address: "м. Київ, вул. Хрещатик, 1", edrpou: code, email: "info@example.com" });
				expect(org.code, "код — послідовний числовий").toMatch(/^\d{8}$/);
				expect([org.title, org.edrpou, org.legal_entity_kind]).toEqual([title, code, "legal_entity"]);
			});
			await test.step("ЄДРПОУ й найменування унікальні серед організацій; некоректний e-mail відхиляється", async () => {
				const base = { doctype: "Organization", legal_entity_kind: "legal_entity", legal_address: "м. Київ" };
				const same_code = await admin.insert({ ...base, title: `Інша ${tag}`, full_name: `Інша ${tag}`, edrpou: code }).catch((e) => e.message);
				expect(same_code).toContain(`Організація з кодом ЄДРПОУ „${code}“ уже існує: „${title}“`);
				const same_title = await admin.insert({ ...base, title, full_name: title, edrpou: unique_edrpou() }).catch((e) => e.message);
				expect(same_title).toContain(`Організація з найменуванням „${title}“ уже існує`);
				const mail = await admin.insert({ ...base, title: `Пошта ${tag}`, full_name: "Пошта", edrpou: unique_edrpou(), email: "не-пошта" }).catch((e) => e.message);
				expect(mail).toContain("Некоректна адреса електронної пошти „не-пошта“");
			});
			await test.step("банківський рахунок організації з IBAN і МФО банку; каса організації", async () => {
				const account = await admin.insert({
					doctype: "Bank Account", owner_type: "organization", owner: org.name, iban: M.iban(DATA.bank_mfo, 26007000000000000n + BigInt(Math.floor(Math.random() * 1e9))), bank: DATA.bank_mfo,
					currency: "UAH", title: `Рахунок ${tag}`,
				});
				expect(account.owner).toBe(org.name);
				const bad_iban = await admin.insert({ doctype: "Bank Account", owner_type: "organization", owner: org.name, iban: "UA00" + "1".repeat(25), bank: DATA.bank_mfo, currency: "UAH", title: `Поганий ${tag}` }).catch((e) => e.message);
				expect(bad_iban, "IBAN з неправильними контрольними цифрами").toContain("не пройшов перевірку контрольних цифр");
				const foreign_mfo = await admin.insert({ doctype: "Bank Account", owner_type: "organization", owner: org.name, iban: M.iban("999999", 26007000000000001n), bank: DATA.bank_mfo, currency: "UAH", title: `МФО ${tag}` }).catch((e) => e.message);
				expect(foreign_mfo, "МФО в IBAN не збігається з МФО банку").toContain("Код банку в IBAN (МФО 999999) не збігається з МФО банку");
				const cash = await admin.insert({ doctype: "Cash Box", title: `Каса ${tag}`, organization: org.name, currency: "UAH" });
				const again = await admin.insert({ doctype: "Cash Box", title: `Каса ${tag}`, organization: org.name, currency: "UAH" }).catch((e) => e.message);
				expect(again, "назва каси унікальна в межах організації").toContain(`Каса „Каса ${tag}“ уже існує в організації`);
				await desk.close_all();
				await desk.open_form("Organization", org.name);
				const cards = await admin.list("Cash Box", { filters: { organization: org.name }, fields: ["name", "title"] });
				expect(cards.map((x) => x.name), "каса організації в довіднику").toContain(cash.name);
			});
			await test.step("картка організації: основна каса й основний рахунок можна вибрати з власних", async () => {
				const mine = await admin.list("Bank Account", { filters: { owner: org.name }, fields: ["name"] });
				const boxes = await admin.list("Cash Box", { filters: { organization: org.name }, fields: ["name"] });
				const updated = await admin.update("Organization", org.name, { main_bank_account: mine[0].name, main_cash_box: boxes[0].name });
				expect([updated.main_bank_account, updated.main_cash_box]).toEqual([mine[0].name, boxes[0].name]);
				const other = await admin.update("Organization", org.name, { main_bank_account: await admin.exists("Bank Account", { title: DATA.bank_account }) }).catch((e) => e.message);
				expect(other, "рахунок чужої організації не може бути основним").toContain("не належить");
			});
		} finally {
			if (org) {
				for (const doctype of ["Bank Account"]) for (const x of await admin.list(doctype, { filters: { owner: org.name }, fields: ["name"] })) await admin.update("Organization", org.name, { main_bank_account: null }).then(() => admin.delete(doctype, x.name)).catch(() => {});
				await admin.update("Organization", org.name, { main_cash_box: null }).catch(() => {});
				await require("../lib/data").drop_organization(admin, org.name).catch(() => {});
			}
		}
	});
});

test.describe("KOM-02", () => {
	test.use({ ignore_console: [/РНОКПП|ПІБ підприємця|дату початку/] });

	test("KOM-02 Організація ФОП: РНОКПП, дата початку діяльності, ЄП 3 група", async ({ page, desk, api, admin, tag }) => {
		const code = unique_rnokpp();
		const pib = "Петренко Петро Петрович";
		const base = { doctype: "Organization", title: `ФОП ${tag}`, full_name: `ФОП ${pib}`, legal_entity_kind: "individual_entrepreneur", legal_address: "м. Львів, вул. Зелена, 5" };
		let org;
		await desk.open();
		try {
			await test.step("вид «ФОП» у формі: з'являються РНОКПП, ПІБ підприємця й дата початку діяльності; код ЄДРПОУ ховається", async () => {
				await desk.new_form("Organization");
				await desk.select("legal_entity_kind", "ФОП");
				for (const f of ["rnokpp", "proprietor_name", "activity_start_date"]) expect(await desk.show_field(f).then(() => true, () => false), `поле ${f} для ФОП`).toBe(true);
				expect(await desk.show_field("edrpou").then(() => true, () => false), "поле «Код ЄДРПОУ» для ФОП приховане").toBe(false);
			});
			await test.step("перевірки сервера: ПІБ, РНОКПП (10 цифр, контрольна цифра), дата початку діяльності обов'язкові", async () => {
				expect(await admin.insert({ ...base, rnokpp: code, activity_start_date: "2020-01-01" }).catch((e) => e.message), "без ПІБ").toContain("Не заповнено поле „ПІБ підприємця“");
				expect(await admin.insert({ ...base, proprietor_name: pib, activity_start_date: "2020-01-01" }).catch((e) => e.message), "без РНОКПП").toContain("Не заповнено поле „РНОКПП");
				const bad = code.slice(0, 9) + ((+code[9] + 1) % 10);
				expect(await admin.insert({ ...base, proprietor_name: pib, rnokpp: bad, activity_start_date: "2020-01-01" }).catch((e) => e.message), "неправильний РНОКПП").toContain(`РНОКПП „${bad}“ не пройшов перевірку`);
				expect(await admin.insert({ ...base, proprietor_name: pib, rnokpp: code }).catch((e) => e.message), "без дати початку діяльності").toContain("Вкажіть дату початку діяльності ФОП");
				expect(await admin.insert({ ...base, proprietor_name: pib, rnokpp: code, activity_start_date: "2999-01-01" }).catch((e) => e.message), "дата в майбутньому").toContain("Дата початку діяльності не може бути в майбутньому");
			});
			await test.step("ФОП записано: РНОКПП, дата початку діяльності; створено «Керівника» й «Головного бухгалтера» з ПІБ підприємця", async () => {
				org = await admin.insert({ ...base, proprietor_name: pib, rnokpp: code, activity_start_date: "2020-01-01" });
				expect([org.rnokpp, org.activity_start_date, org.legal_entity_kind]).toEqual([code, "2020-01-01", "individual_entrepreneur"]);
				const people = await admin.list("Responsible Person", { filters: { organization: org.name }, fields: ["responsible_kind", "person_name", "valid_from"] });
				expect(people.map((x) => [x.responsible_kind, x.person_name]).sort(), "відповідальні особи ФОП").toEqual([["chief_accountant", pib], ["head", pib]].sort());
			});
			await test.step("відмова від РНОКПП: замість коду — серія і номер паспорта", async () => {
				const refused = { ...base, title: `ФОП-П ${tag}`, proprietor_name: pib, activity_start_date: "2020-01-01", refused_rnokpp: 1 };
				expect(await admin.insert(refused).catch((e) => e.message)).toContain("Не заповнено поле „Серія і номер паспорта“");
				const ok = await admin.insert({ ...refused, passport_series_number: "АА123456" });
				expect([ok.passport_series_number, ok.rnokpp || null]).toEqual(["АА123456", null]);
				await require("../lib/data").drop_organization(admin, ok.name);
			});
			await test.step("облікова політика ФОП: єдиний податок 3 група, ставка 5 %; поточна система — в картці організації", async () => {
				const first = today().slice(0, 8) + "01";
				const policy = await admin.insert({ doctype: "Accounting Policy", organization: org.name, valid_from: first, tax_system: "simplified_3", single_tax_rate: 5, cost_method: "average_month", ssc_self_payer: 1, ssc_base_kind: "minimum" });
				expect([policy.tax_system, policy.single_tax_rate, policy.vat_payer]).toEqual(["simplified_3", 5, 0]);
				expect((await admin.get_doc("Organization", org.name)).current_tax_system, "поточна система в картці").toBe("simplified_3");
				await desk.close_all();
				await desk.open_form("Organization", org.name);
				expect(await desk.value("current_tax_system")).toBe("simplified_3");
				await expect(desk.active()).toContainText("Єдиний податок, 3 група");
				const s1 = await admin.insert({ doctype: "Accounting Policy", organization: org.name, valid_from: "2020-02-01", tax_system: "simplified_1", cost_method: "average_month", ssc_self_payer: 1, ssc_base_kind: "minimum" });
				expect(s1.vat_payer, "1 група не є платником ПДВ").toBe(0);
				expect(await admin.insert({ doctype: "Accounting Policy", organization: org.name, valid_from: "2020-03-01", tax_system: "simplified_1", vat_payer: 1, cost_method: "average_month", ssc_self_payer: 1, ssc_base_kind: "minimum" }).catch((e) => e.message)).toContain("Платники єдиного податку 1 і 2 груп не можуть бути платниками ПДВ");
			});
		} finally {
			if (org) {
				for (const x of await admin.list("Accounting Policy", { filters: { organization: org.name }, fields: ["name", "valid_from"], order_by: "valid_from desc" })) await admin.delete("Accounting Policy", x.name).catch(() => {});
				await require("../lib/data").drop_organization(admin, org.name).catch(() => {});
			}
		}
	});
});

test.describe("KOM-03", () => {
	test.use({ ignore_console: [/ІПН|облікову політику вже задано|недоступна|Ставка має бути|Квартальна/] });

	test("KOM-03 Облікова політика: запис з дати, платник ПДВ, метод собівартості; поточна система в картці", async ({ page, desk, api, admin, tag }) => {
		// BUG KOM-03-1: при створенні організації не створюється перший запис облікової політики (docs: облікова-політика.md «Хто пише») — docs/тестування/дефекти/KOM-03-1.md
		test.fail(true, "BUG KOM-03-1");
		// BUG KOM-03-2: дата не з першого числа приводиться до першого без повідомлення (docs: облікова-політика.md «Діє з») — docs/тестування/дефекти/KOM-03-2.md
		test.fail(true, "BUG KOM-03-2");
		const org = await admin.insert({
			doctype: "Organization", title: `ТОВ ${tag}`, full_name: `ТОВ ${tag}`, legal_entity_kind: "legal_entity", edrpou: unique_edrpou(), legal_address: "м. Київ",
		});
		const policy = (values) => ({ doctype: "Accounting Policy", organization: org.name, tax_system: "general", cost_method: "average_month", ...values });
		try {
			await test.step("нова організація: перший запис політики — з першого числа поточного місяця, загальна система, неплатник ПДВ, середня за місяць", async () => {
				const first = await admin.list("Accounting Policy", { filters: { organization: org.name }, fields: ["valid_from", "tax_system", "vat_payer", "cost_method"] });
				expect.soft(first, "перший запис облікової політики — BUG KOM-03-1").toEqual([{ valid_from: `${today().slice(0, 8)}01`, tax_system: "general", vat_payer: 0, cost_method: "average_month" }]);
				if (first.length) await admin.delete("Accounting Policy", (await admin.list("Accounting Policy", { filters: { organization: org.name } }))[0].name);
			});
			await test.step("запис діє з першого числа місяця: дата 15.03 приводиться до 01.03 з повідомленням; повтор для місяця відхиляється", async () => {
				const res = await admin.request("POST", "/api/resource/Accounting Policy", policy({ valid_from: "2026-03-15" }));
				expect(res.data.valid_from, "дату приведено до початку місяця").toBe("2026-03-01");
				expect.soft(res._server_messages || "", "повідомлення про зміну дати — BUG KOM-03-2").toContain("Облікова політика діє з початку місяця: дату змінено на");
				const dup = await admin.insert(policy({ valid_from: "2026-03-01" })).catch((e) => e.message);
				expect(dup).toContain("облікову політику вже задано");
			});
			await test.step("платник ПДВ: без ІПН організації запис відхиляється; з ІПН — записано, метод собівартості FIFO з дати", async () => {
				const no_ipn = await admin.insert(policy({ valid_from: "2026-04-01", vat_payer: 1 })).catch((e) => e.message);
				expect(no_ipn).toContain(`Для платника ПДВ в організації „${org.name}“ має бути заповнено ІПН`);
				await admin.update("Organization", org.name, { vat_number: "123456789012" });
				const payer = await admin.insert(policy({ valid_from: "2026-04-01", vat_payer: 1, cost_method: "fifo", vat_return_periodicity: "month" }));
				expect([payer.vat_payer, payer.cost_method, payer.valid_from]).toEqual([1, "fifo", "2026-04-01"]);
			});
			await test.step("допустимі комбінації: юрособа не може бути на ЄП 1 групи; квартальна декларація — лише для ЄП; ставка 0…100", async () => {
				expect(await admin.insert(policy({ valid_from: "2026-05-01", tax_system: "simplified_1" })).catch((e) => e.message)).toContain("недоступна для юридичної особи");
				expect(await admin.insert(policy({ valid_from: "2026-05-01", vat_payer: 1, vat_return_periodicity: "quarter" })).catch((e) => e.message)).toContain("Квартальна декларація з ПДВ доступна лише платникам єдиного податку");
				expect(await admin.insert(policy({ valid_from: "2026-05-01", tax_system: "simplified_3", single_tax_rate: 101 })).catch((e) => e.message)).toContain("Ставка має бути в межах від 0 до 100");
			});
			await test.step("поточна система в картці організації: остання політика, чинна на сьогодні", async () => {
				const current = `${today().slice(0, 8)}01`;
				if (current > "2026-04-01") await admin.insert(policy({ valid_from: current, tax_system: "simplified_3", single_tax_rate: 3, vat_payer: 1, vat_return_periodicity: "quarter", cost_method: "fifo" }));
				const expected = current > "2026-04-01" ? "simplified_3" : "general";
				await desk.open();
				await desk.open_form("Organization", org.name);
				expect(await desk.value("current_tax_system"), "поточна система оподаткування (розрахункове поле)").toBe(expected);
				await expect(desk.active()).toContainText(expected === "simplified_3" ? "Єдиний податок, 3 група" : "Загальна система");
			});
		} finally {
			for (const x of await admin.list("Accounting Policy", { filters: { organization: org.name }, fields: ["name"], order_by: "valid_from desc" })) await admin.delete("Accounting Policy", x.name).catch(() => {});
			await require("../lib/data").drop_organization(admin, org.name).catch(() => {});
		}
	});
});

test.describe("KOM-04", () => {
	test.use({ ignore_console: [/Недійсний вираз|use_order_scheme_option|уже існує в групі|не є групою|Група не може|недоступна для підрозділу|Не заповнено|видаляти заборонено|не можна видалити/] });

	test("KOM-04 Структурні одиниці: склад, підрозділ, ієрархія, заборона дублю назви в групі", async ({ page, desk, api, admin, tag }) => {
		test.fail(true, "BUG KOM-04-1");
		const made = [];
		const unit = async (values) => {
			const row = await admin.insert({ doctype: "Business Unit", ...values });
			made.push(row.name);
			return row;
		};
		const group = await unit({ title: `Склади Київ ${tag}`, is_group: 1 });
		const group2 = await unit({ title: `Склади Львів ${tag}`, is_group: 1 });
		await desk.open();
		try {
			await test.step("нова форма структурної одиниці відкривається без помилок; склад у групі записано, код присвоєно автоматично", async () => {
				await desk.new_form("Business Unit");
				// BUG KOM-04-1: нова форма структурної одиниці показує помилку «Недійсний вираз "depends_on"» (doc.__onload у виразі видимості) і діалог з'являється знову
				// після кожного оновлення — заповнити форму неможливо — docs/тестування/дефекти/KOM-04-1.md
				await page.waitForTimeout(1000);
				expect.soft((await S.messages(page)).join(" "), "форма структурної одиниці відкривається без помилки — BUG KOM-04-1").not.toContain("Недійсний вираз");
				expect(await desk.value("unit_type"), "тип за замовчуванням — «Склад»").toBe("warehouse");
				await page.evaluate(() => document.querySelectorAll(".modal.show, .modal-backdrop").forEach((e) => e.remove()));
				// форму заповнити не вдається (діалог повертається): запис створюється через API
				const row = await unit({ title: `Склад ${tag}`, parent_business_unit: group.name, unit_type: "warehouse" });
				expect([row.title, row.parent_business_unit, row.unit_type]).toEqual([`Склад ${tag}`, group.name, "warehouse"]);
				expect(row.code, "код присвоєно автоматично").toMatch(/^\d{8}$/);
			});
			await test.step("підрозділ у тій самій групі; ієрархія: група → елементи", async () => {
				const dep = await unit({ title: `Підрозділ ${tag}`, parent_business_unit: group.name, unit_type: "department" });
				expect(dep.unit_type).toBe("department");
				const children = await admin.list("Business Unit", { filters: { parent_business_unit: group.name }, fields: ["title", "unit_type"], order_by: "title asc" });
				expect(children.map((x) => [x.title, x.unit_type]).sort()).toEqual([[`Підрозділ ${tag}`, "department"], [`Склад ${tag}`, "warehouse"]].sort());
				await desk.close_all();
				await desk.open_list("Business Unit");
				await expect(desk.active()).toContainText(group.title);
			});
			await test.step("заборона дублю назви в групі: в тій самій групі відхиляється, в іншій групі й у корені — можна", async () => {
				const dup = await admin.insert({ doctype: "Business Unit", title: `Склад ${tag}`, parent_business_unit: group.name, unit_type: "warehouse" }).catch((e) => e.message);
				expect(dup).toContain(`Структурна одиниця „Склад ${tag}“ уже існує в групі „${group.title}“`);
				expect((await unit({ title: `Склад ${tag}`, parent_business_unit: group2.name, unit_type: "warehouse" })).parent_business_unit, "та сама назва в іншій групі").toBe(group2.name);
				expect((await unit({ title: `Склад ${tag}`, unit_type: "warehouse" })).title, "та сама назва в корені").toBe(`Склад ${tag}`);
			});
			await test.step("батьківською може бути лише група; цикл у групах відхиляється", async () => {
				const leaf = await admin.get_doc("Business Unit", made.find((n) => true) && (await admin.exists("Business Unit", { title: `Склад ${tag}`, parent_business_unit: group.name })));
				const not_group = await admin.insert({ doctype: "Business Unit", title: `Вкладений ${tag}`, parent_business_unit: leaf.name, unit_type: "warehouse" }).catch((e) => e.message);
				expect(not_group).toContain(`„${leaf.title}“ не є групою`);
				const sub = await unit({ title: `Підгрупа ${tag}`, is_group: 1, parent_business_unit: group.name });
				const cycle = await admin.update("Business Unit", group.name, { parent_business_unit: sub.name }).catch((e) => e.message);
				expect(cycle).toContain("Група не може бути підпорядкована сама собі або власній підгрупі");
			});
			await test.step("тип обов'язковий для елемента; ордерна схема й комірки недоступні для підрозділу", async () => {
				expect(await admin.insert({ doctype: "Business Unit", title: `Без типу ${tag}`, unit_type: "" }).catch((e) => e.message)).toContain("Не заповнено поле „Тип“");
				const bad = await admin.insert({ doctype: "Business Unit", title: `Підр ${tag}`, unit_type: "department", use_bins: 1 }).catch((e) => e.message);
				expect(bad).toContain("недоступна для підрозділу");
			});
			await test.step("предвизначені «Основний склад» і «Основний підрозділ» видаляти заборонено", async () => {
				const predefined = await admin.list("Business Unit", { filters: { predefined: ["is", "set"] }, fields: ["name", "title", "predefined"] });
				expect(predefined.map((x) => x.predefined).sort(), "предвизначені елементи").toEqual(["main_department", "main_warehouse"]);
				for (const p of predefined) expect(await admin.delete("Business Unit", p.name).then(() => "видалено", (e) => e.message), `видалення «${p.title}»`).not.toBe("видалено");
			});
		} finally {
			for (const name of made.reverse()) await admin.delete("Business Unit", name).catch(() => {});
			for (const g of [group, group2]) await admin.delete("Business Unit", g.name).catch(() => {});
		}
	});
});

test.describe("KOM-07", () => {
	test.use({ ignore_console: [/не належить|не є складом|не є підрозділом|Не вдалося/] });

	test("KOM-07 Користувачі й основні значення: новий користувач, основна організація/склад/каса підставляються в документи", async ({ page, desk, api, admin, tag }) => {
		test.fail(true, "BUG KOM-07-1");
		const r = await refs(admin);
		const mail = `e2e-usr-${tag.toLowerCase()}@hivefirm.test`;
		const boxes = await admin.list("Cash Box", { filters: { title: DATA.cash_box }, fields: ["name"] });
		const account = await admin.exists("Bank Account", { title: DATA.bank_account });
		const mine = await admin.get_doc("User Default", "e2e@hivefirm.test").catch(() => null);

		await test.step("новий користувач: запис основних значень створюється разом із ним; організація — єдина організація бази, питати про перезаповнення цін — так", async () => {
			await admin.insert({ doctype: "User", email: mail, first_name: "Користувач", last_name: tag, enabled: 1, user_type: "System User", language: "uk", send_welcome_email: 0, roles: [{ role: "Менеджер з продажу" }] });
			const defaults = await admin.get_doc("User Default", mail);
			const orgs = await admin.list("Organization", { filters: { deletion_mark: 0 }, fields: ["name"] });
			expect(defaults.organization || null, "основна організація — єдина організація бази, якщо вона одна").toBe(orgs.length === 1 ? orgs[0].name : null);
			expect(defaults.ask_price_refill, "питати про перезаповнення цін — за замовчуванням так").toBe(1);
		});
		await test.step("основні значення перевіряються: склад — лише склад/магазин, підрозділ — лише підрозділ, рахунок — основної організації", async () => {
			const department = r.department;
			const warehouse = r.warehouse;
			// BUG KOM-07-1: тексти відмов записують найменування в прямі лапки "…" замість „…“ (docs: налаштування-користувачів.md:77, 86) — docs/тестування/дефекти/KOM-07-1.md
			const bad_wh = await admin.update("User Default", mail, { warehouse: department }).catch((e) => e.message);
			expect(bad_wh, "підрозділ у полі «Склад»").toMatch(/не є складом/);
			expect.soft(bad_wh, "текст за docs — BUG KOM-07-1").toContain("Структурна одиниця „Підрозділ E2E“ не є складом");
			const bad_dep = await admin.update("User Default", mail, { department: warehouse }).catch((e) => e.message);
			expect(bad_dep, "склад у полі «Підрозділ»").toMatch(/не є підрозділом/);
			expect.soft(bad_dep, "текст за docs — BUG KOM-07-1").toContain("Структурна одиниця „Склад E2E“ не є підрозділом");
			const updated = await admin.update("User Default", mail, { organization: r.organization, warehouse, department, cash_box: boxes[0].name, bank_account: account });
			expect([updated.organization, updated.warehouse, updated.department, updated.cash_box, updated.bank_account]).toEqual([r.organization, warehouse, department, boxes[0].name, account]);
		});
		await test.step("основні значення тестового користувача підставляються в нові документи: організація й підрозділ — в замовлення, склад — у видаткову, каса — в надходження", async () => {
			const original = mine ? { warehouse: mine.warehouse, department: mine.department, cash_box: mine.cash_box, organization: mine.organization } : null;
			const cash_box = await M.make_cash_box(admin, tag);
			const warehouse = (await admin.insert({ doctype: "Business Unit", title: `Склад ${tag}`, unit_type: "warehouse" })).name;
			try {
				await admin.update("User Default", "e2e@hivefirm.test", { organization: r.organization, warehouse, department: r.department, cash_box: cash_box.name });
				await page.reload();
				await desk.open();
				await desk.new_doc("Customer Order");
				const order = { organization: await desk.value("organization"), department: await desk.value("department") };
				expect.soft(order, "нове замовлення покупця: основна організація й підрозділ з налаштувань — BUG KOM-07-1").toEqual({ organization: r.organization, department: r.department });
				await desk.close_all();
				await desk.new_doc("Sales Shipment");
				expect.soft(await desk.value("warehouse"), "нова видаткова накладна: основний склад — BUG KOM-07-1").toBe(warehouse);
				await desk.close_all();
				await desk.new_doc("Cash Receipt");
				expect.soft(await desk.value("cash_box"), "нове надходження в касу: основна каса — BUG KOM-07-1").toBe(cash_box.name);
			} finally {
				await admin.update("User Default", "e2e@hivefirm.test", original || { warehouse: null, department: null, cash_box: null });
				await admin.delete("Business Unit", warehouse).catch(() => {});
			}
		});
		await test.step("користувач без ролей Адміністратор/Керівник бачить лише свій запис основних значень", async () => {
			const user = await S.user_with_roles(admin, mail, ["Менеджер з продажу"]);
			const rows = await user.list("User Default", { fields: ["user"] });
			expect(rows.map((x) => x.user), "менеджер бачить лише свої значення").toEqual([mail]);
		});
	});
});

test.describe("KOM-08", () => {
	test.use({ ignore_console: [/Префікс|Кількість цифр|уже існує|недопустимі/] });

	test("KOM-08 Нумерація: префікс організації в номері документа, нумерація з нового року", async ({ page, desk, api, admin, tag }) => {
		test.fail(true, "BUG KOM-08-1");
		const prefix = `К${Math.floor(10 + Math.random() * 89)}`;
		const org = await admin.insert({
			doctype: "Organization", title: `ТОВ ${tag}`, full_name: `ТОВ ${tag}`, legal_entity_kind: "legal_entity", edrpou: unique_edrpou(), legal_address: "м. Київ", document_prefix: prefix,
		});
		const r = await refs(api);
		const customer = await require("../lib/data").make_counterparty(api, tag);
		const contract = await require("../lib/data").make_contract(api, customer.name, org.name);
		const item = await require("../lib/data").make_item(api, tag);
		const made = [];
		// чернетка замовлення покупця організації тесту на дату
		const order = async (posting_date) => {
			const doc = await api.insert({
				doctype: "Customer Order", counterparty: customer.name, contract: contract.name, organization: org.name, department: r.department, order_state: r.customer_order_state, currency: "UAH",
				exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable", posting_date,
				inventory: [{ item: item.name, qty: 1, uom_doctype: "UOM", uom: r.uom, price: 100, amount: 100, vat_rate: r.vat_rate, vat_amount: 20, total: 120 }],
			});
			made.push(doc.name);
			return doc.name;
		};
		let rule;
		try {
			await test.step("префікс організації: тільки літери, цифри й дефіс; унікальний серед організацій", async () => {
				const bad = await admin.update("Organization", org.name, { document_prefix: "А Б" }).catch((e) => e.message);
				expect(bad).toContain("Префікс містить недопустимі символи");
				const other = await admin.insert({ doctype: "Organization", title: `ТОВ-2 ${tag}`, full_name: "ТОВ-2", legal_entity_kind: "legal_entity", edrpou: unique_edrpou(), legal_address: "м. Київ", document_prefix: prefix }).catch((e) => e.message);
				expect(other).toContain(`Префікс „${prefix}“ уже використовується організацією`);
			});
			await test.step("правило нумерації з областю «організація»: перевірки (цифр 1…12, область потребує поля, префікс без пробілів)", async () => {
				const base = { doctype: "Numbering Setting", ref_doctype: "Customer Order", scope: org.name, scope_field: "organization", date_field: "posting_date", prefix, separator: "-", digits: 8, reset: "yearly" };
				// BUG KOM-08-1: відмова «Digits must be from 1 to 12» англійською (docs: нумерація.md:107 — «Кількість цифр має бути від 1 до 12») — docs/тестування/дефекти/KOM-08-1.md
				const digits = await admin.insert({ ...base, digits: 13 }).catch((e) => e.message);
				expect(digits, "13 цифр у лічильнику відхиляється").toMatch(/1 (до|to) 12/);
				expect.soft(digits, "текст відмови за docs — BUG KOM-08-1").toContain("Кількість цифр має бути від 1 до 12");
				const spaced = await admin.insert({ ...base, prefix: "А Б" }).catch((e) => e.message);
				expect(typeof spaced === "string" ? spaced : "записано", "префікс із пробілом").toMatch(/Префікс|prefix|Prefix/);
				expect.soft(spaced, "текст відмови за docs — BUG KOM-08-1").toContain("Префікс містить недопустимі символи");
				const no_field = await admin.insert({ ...base, scope_field: "" }).catch((e) => e.message);
				expect(typeof no_field === "string" ? no_field : "записано", "область без поля області").toMatch(/поле області|scope field|Scope field/i);
				expect.soft(no_field, "текст відмови за docs — BUG KOM-08-1").toContain("Вкажіть поле області");
				rule = await admin.insert(base);
				expect(rule.prefix).toBe(prefix);
				const again = await admin.insert(base).catch((e) => e.message);
				expect(again, "правило для пари «вид + область» одне").toMatch(/already exists|уже існує|вже існує/);
				expect.soft(again, "текст відмови за docs — BUG KOM-08-1").toContain("Правило нумерації для цього виду документа й області вже існує");
			});
			await test.step("номер документа організації: префікс організації, двозначний рік, лічильник з 8 цифр; наступний документ — +1", async () => {
				const first = await order("2026-05-10");
				const second = await order("2026-05-11");
				expect(first, "перший номер року").toBe(`${prefix}-26-00000001`);
				expect(second, "наступний номер").toBe(`${prefix}-26-00000002`);
			});
			await test.step("нумерація з нового року: документ 2027 року починає лічильник з 1, лічильник 2026 року не змінюється", async () => {
				const next_year = await order("2027-01-15");
				expect(next_year, "перший номер нового року").toBe(`${prefix}-27-00000001`);
				expect(await order("2026-06-01"), "лічильник 2026 року продовжується").toBe(`${prefix}-26-00000003`);
			});
			await test.step("номер видно в картці документа; документ іншої організації нумерується за правилом без області", async () => {
				await desk.open();
				await desk.open_form("Customer Order", made[0]);
				await expect(desk.active()).toContainText(made[0]);
				const foreign = await require("../lib/data").make_customer_order(api, tag);
				expect(foreign.order.name, "документ іншої організації — префікс правила без області («ТД»)").toMatch(/^ТД-\d{2}-\d{8}$/);
				made.push(foreign.order.name);
			});
		} finally {
			for (const name of made) await admin.delete("Customer Order", name).catch(() => {});
			if (rule) await admin.delete("Numbering Setting", rule.name).catch(() => {});
			await drop_organization(admin, org.name).catch(() => {});
		}
	});
});

test("KOM-09 Введення початкових залишків: залишки запасів, грошей, розрахунків → звіти показують їх", async ({ page, desk, api, admin, tag }) => {
	// BUG KOM-09-1: документ «Введення початкових залишків» не створюється: «Вид документа не нумерується за правилами» (правило нумерації «ПЗ» не створюється) —
	// docs/тестування/дефекти/KOM-09-1.md
	test.fail(true, "BUG KOM-09-1");
	const m = await M.money_refs(api);
	const { make_counterparty, make_contract, make_item, make_warehouse } = require("../lib/data");
	const settings = await admin.get_doc("HiveFirm Settings", "HiveFirm Settings");
	const start = new Date(`${settings.accounting_start_date}T12:00:00Z`);
	start.setUTCDate(start.getUTCDate() - 1);
	const before = start.toISOString().slice(0, 10); // кінець дня, що передує даті початку обліку
	const warehouse = await make_warehouse(api, tag);
	const cash_box = await M.make_cash_box(admin, tag);
	const customer = await make_counterparty(api, tag);
	const contract = await make_contract(api, customer.name, m.organization);
	const item = await make_item(api, tag);
	const head = (kind, rows) => ({ doctype: "Opening Balance Entry", operation_kind: kind, organization: m.organization, posting_date: before, posting_time: "23:59:59", ...rows });

	const stock_doc = await api.submit(head("inventory", {
		business_unit: warehouse.name,
		inventory: [{ item: item.name, qty: 10, uom_doctype: "UOM", uom: m.uom, conversion_factor: 1, price: 30, amount: 300 }],
	}));
	const cash_doc = await api.submit(head("cash", {
		cash: [{ cash_type: "cash", cash_box: cash_box.name, currency: "UAH", amount: 500, exchange_rate: 1, exchange_multiplicity: 1, amount_accounting: 500 }],
	}));
	const debt_doc = await api.submit(head("customer_settlements", {
		customer_settlements: [{ counterparty: customer.name, contract: contract.name, settlement_type: "debt", currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, amount_currency: 1000, amount: 1000 }],
	}));
	const period = { date_from: settings.accounting_start_date, date_to: M.days_ago(0) };

	await test.step("документи введення залишків проведено: номер за правилом «ПЗ», дата — кінець дня перед початком обліку, сума документа", async () => {
		for (const doc of [stock_doc, cash_doc, debt_doc]) expect(doc.docstatus).toBe(1);
		expect((await api.get_doc("Opening Balance Entry", stock_doc.name)).document_amount, "сума документа «Запаси»").toBe(300);
		expect((await api.get_doc("Opening Balance Entry", cash_doc.name)).document_amount).toBe(500);
		expect((await api.get_doc("Opening Balance Entry", debt_doc.name)).document_amount).toBe(1000);
		expect(stock_doc.name, "номер документа введення залишків").toMatch(/^ПЗ-/);
	});
	await test.step("регістри: запаси 10 × 30, гроші 500, борг покупця 1000", async () => {
		expect(await S.balance(api, "Stock", { item: item.name, warehouse: warehouse.name }), "запаси, кількість").toBe(10);
		expect(await S.balance(api, "Stock", { item: item.name, warehouse: warehouse.name }, "amount"), "запаси, собівартість").toBe(300);
		expect(await M.cash_balance(api, cash_box.name, "cash")).toBe(500);
		expect(await M.customer_balance(api, customer.name, "debt", contract.name)).toBe(1000);
	});
	await desk.open();
	await test.step("звіт «Залишки запасів»: початковий залишок на початок обліку 10 / 300", async () => {
		const rows = await desk.report("Stock Balance Report", { ...period, warehouse: [warehouse.name], item: [item.name] });
		const line = rows.find((x) => x.drill_warehouse === warehouse.name && x.drill_item === item.name && x.indent === 1);
		expect(line, "рядок складу й номенклатури").toBeTruthy();
		expect([line.opening_qty, line.closing_qty, line.closing_cost], "початковий залишок, кінцевий залишок, собівартість").toEqual([10, 10, 300]);
	});
	await test.step("звіт «Залишки грошових коштів»: початковий залишок каси 500", async () => {
		const rows = await S.report(desk, "Cash Balance Report", { ...period, cash_kind: "cash", cash_account: cash_box.name });
		const line = rows.find((x) => x.row_key && x.row_key.cash_account === cash_box.name);
		expect(line, "рядок каси").toBeTruthy();
		expect([line.opening, line.receipt, line.expense, line.closing]).toEqual([500, 0, 0, 500]);
	});
	await test.step("звіт «Розрахунки з покупцями»: борг контрагента на початок і кінець 1000", async () => {
		const rows = await S.report(desk, "Customer Settlements Report", { ...period, organization: m.organization, counterparty: customer.name });
		const line = rows.find((x) => x.counterparty === customer.name && x.contract === contract.name);
		expect(line, "рядок контрагента й договору").toBeTruthy();
		expect([line.debt_opening, line.debt_closing]).toEqual([1000, 1000]);
	});
	await test.step("скасування проведення документа введення знімає залишок з регістру", async () => {
		await api.call("frappe.client.cancel", { doctype: "Opening Balance Entry", name: cash_doc.name });
		expect(await M.cash_balance(api, cash_box.name, "cash")).toBe(0);
	});
});

test.describe("KOM-06", () => {
	test.use({ ignore_console: [/Курс має бути|Кратність має бути|уже встановлено|не встановлюється|за допустимі межі/] });

	test("KOM-06 Курси валют: ручне введення, завантаження НБУ", async ({ page, desk, api, admin, tag }) => {
		test.fail(true, "BUG KOM-06-1");
		const day = (offset) => M.days_ago(-offset);
		const [d_manual, d_nbu, d_old] = [M.days_ago(0), M.days_ago(4), M.days_ago(5)];
		const rates = (filters = {}) => admin.list("Currency Rate", { filters: { currency: "USD", ...filters }, fields: ["name", "rate_date", "rate", "multiplicity", "source", "loaded_at"] });
		const classifier = await admin.call("hivefirm.company.doctype.currency.classifier.pick_from_classifier", { code: "USD" });
		const before = await admin.get_doc("Currency", "USD");
		// валюта USD із класифікатора (довідник валют сайту не містить її найменування й форм прописом); спосіб — «Завантаження з НБУ»
		await admin.update("Currency", "USD", { ...classifier, rate_method: "nbu_download" });
		const created = [];
		const nbu_import = async (date_from, date_to, overwrite_manual = 0) => {
			const doc = await admin.get_doc("Currency Rate Import", "Currency Rate Import");
			const res = await admin.request("POST", "/api/method/run_doc_method", {
				docs: JSON.stringify({ ...doc, date_from, date_to, overwrite_manual, currencies: [{ doctype: "Currency Rate Import Item", currency: "USD" }] }), method: "run",
			});
			return res.message;
		};
		for (const x of await rates({ rate_date: ["in", [d_manual, d_nbu, d_old]] })) await admin.delete("Currency Rate", x.name);
		await desk.open();
		const multi_currency = (await admin.get_doc("HiveFirm Settings", "HiveFirm Settings")).use_multi_currency;
		// курси валют доступні при ввімкненому «Обліку у валютах» (docs: курси-валют.md, константи.md)
		await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_multi_currency: 1 });
		await page.reload();
		await desk.open();
		try {
			await test.step("ручне введення в формі: дата за замовчуванням — сьогодні, кратність 1, джерело «Введено вручну»", async () => {
				// BUG KOM-06-1: у списку «Курси валют» немає команди створення запису (є лише «Скопіювати запис» і «Завантажити курси») — docs/тестування/дефекти/KOM-06-1.md
				await desk.open_list("Currency Rate");
				expect.soft(await desk.active().locator(".primary-action").filter({ visible: true }).count(), "у списку курсів є команда створення запису — BUG KOM-06-1").toBeGreaterThan(0);
				await desk.new_doc("Currency Rate");
				expect(await desk.value("rate_date"), "дата курсу за замовчуванням — поточна").toBe(d_manual);
				expect(await desk.value("multiplicity"), "кратність за замовчуванням 1").toBe(1);
				// BUG KOM-06-1 (друга ознака): форма нового курсу відкривається лише для читання — поля «Валюта», «Курс» не редагуються, кнопки запису немає
				const editable = await desk.field("rate").locator("input").filter({ visible: true }).count();
				expect.soft(editable, "поле «Курс» нового запису редагується — BUG KOM-06-1").toBeGreaterThan(0);
				// ручне введення форма не дозволяє: запис — через API
				const row = await admin.insert({ doctype: "Currency Rate", currency: "USD", rate_date: d_manual, rate: 41.5, multiplicity: 1, source: "manual" });
				expect([row.rate, row.multiplicity, row.source, row.loaded_at || null]).toEqual([41.5, 1, "manual", null]);
				created.push(row.name);
			});
			await test.step("перевірки запису: курс > 0, кратність ≥ 1, унікальність пари, валюта обліку без курсу, дата в межах", async () => {
				const base = { doctype: "Currency Rate", currency: "USD", rate_date: d_old, rate: 41.5, multiplicity: 1, source: "manual" };
				expect(await admin.insert({ ...base, rate: 0 }).catch((e) => e.message)).toContain("Курс має бути більшим за нуль");
				expect(await admin.insert({ ...base, multiplicity: 0 }).catch((e) => e.message)).toContain("Кратність має бути цілим числом, не меншим за 1");
				expect(await admin.insert({ ...base, rate_date: d_manual }).catch((e) => e.message)).toContain("курс уже встановлено");
				expect(await admin.insert({ ...base, currency: "UAH" }).catch((e) => e.message)).toContain("Для валюти обліку курс не встановлюється (завжди 1)");
				expect(await admin.insert({ ...base, rate_date: "2999-01-01" }).catch((e) => e.message)).toContain("Дата курсу виходить за допустимі межі");
			});
			await test.step("завантаження з НБУ за день без курсу: курс створено з джерелом «Завантажено з НБУ», дата завантаження заповнена", async () => {
				const result = await nbu_import(d_nbu, d_nbu);
				expect([result.created, result.errors], `протокол: ${JSON.stringify(result.protocol)}`).toEqual([1, 0]);
				const row = (await rates({ rate_date: d_nbu }))[0];
				expect(row.source).toBe("nbu");
				expect(row.rate, "курс НБУ > 0").toBeGreaterThan(0);
				expect(row.loaded_at, "дата завантаження").toBeTruthy();
				created.push(row.name);
			});
			await test.step("повторне завантаження не перезаписує введений вручну курс, а з «Перезаписувати введені вручну» — перезаписує", async () => {
				const skipped = await nbu_import(d_manual, d_manual);
				expect(skipped.skipped, "курс на сьогодні введено вручну").toBe(1);
				expect((await rates({ rate_date: d_manual }))[0], "введений вручну курс не змінено").toMatchObject({ rate: 41.5, source: "manual" });
				const overwritten = await nbu_import(d_manual, d_manual, 1);
				expect([overwritten.updated, overwritten.errors], JSON.stringify(overwritten.protocol)).toEqual([1, 0]);
				expect((await rates({ rate_date: d_manual }))[0].source, "джерело після перезапису").toBe("nbu");
			});
			await test.step("завантаження за період: початок пізніший за кінець відхиляється; валюта з ручним способом не завантажується", async () => {
				const bad = await nbu_import(d_manual, d_old).catch((e) => e.message);
				expect(typeof bad === "string" ? bad : "завантажено").toContain("Початок періоду пізніший за кінець");
				await admin.update("Currency", "USD", { rate_method: "manual" });
				const refused = await nbu_import(d_old, d_old).catch((e) => e.message);
				expect(typeof refused === "string" ? refused : "завантажено").toContain("Валюта „USD“ не завантажується з НБУ — змініть спосіб встановлення курсу");
			});
			await test.step("список «Курси валют» показує записи валюти", async () => {
				await desk.open_list("Currency Rate");
				await desk.list_filter_link("currency", "USD");
				await expect(desk.list_rows().first()).toBeVisible();
				expect(await desk.list_rows().count(), "записи USD у списку").toBeGreaterThanOrEqual(2);
			});
		} finally {
			for (const x of await rates({ rate_date: ["in", [d_manual, d_nbu, d_old]] })) await admin.delete("Currency Rate", x.name).catch(() => {});
			await admin.update("Currency", "USD", { rate_method: before.rate_method }).catch(() => {});
			await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_multi_currency: multi_currency }).catch(() => {});
		}
	});
});

test("KOM-10 Додаткові реквізити: новий реквізит з'являється у формі й фільтрі списку", async ({ page, desk, api, admin, tag }) => {
	// BUG KOM-10-1: форма й список контрагента не підтримують додаткові реквізити: у документі немає таблиці значень `attribute_values`, блок «Додаткові реквізити» не
	// показується, відбору за реквізитом немає (docs: додаткові-реквізити.md, види-додаткових-реквізитів.md) — docs/тестування/дефекти/KOM-10-1.md
	test.fail(true, "BUG KOM-10-1");
	const multi = (await admin.get_doc("HiveFirm Settings", "HiveFirm Settings")).use_additional_attributes;
	await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_additional_attributes: 1 });
	let kind, set, counterparty;
	try {
		await test.step("вид реквізиту «Рядок» для контрагентів у наборі «Загальні»: запис, перевірки", async () => {
			expect(await admin.insert({ doctype: "Additional Attribute Kind", title: `Без типу ${tag}`, scope: "counterparty" }).catch((e) => e.message), "вид без типу значення").toContain("Вкажіть тип значення");
			kind = await admin.insert({ doctype: "Additional Attribute Kind", title: `Реквізит ${tag}`, scope: "counterparty", value_types: [{ value_type: "Data" }] });
			expect(await admin.insert({ doctype: "Additional Attribute Kind", title: `Реквізит ${tag}`, scope: "counterparty", value_types: [{ value_type: "Data" }] }).catch((e) => e.message)).toContain(`Додатковий реквізит „Реквізит ${tag}“ уже існує`);
			set = (await admin.list("Additional Attribute", { filters: { scope: "counterparty", predefined: 1 }, fields: ["name"] }))[0];
			const doc = await admin.get_doc("Additional Attribute", set.name);
			await admin.update("Additional Attribute", set.name, { attributes: [...(doc.attributes || []), { attribute_kind: kind.name }] });
		});
		counterparty = await make_cp(api, tag);
		await test.step("сервер включає вид у картку контрагента (набір «Загальні»)", async () => {
			const kinds = await admin.call("hivefirm.company.api.get_object_attributes", { doctype: "Counterparty", name: counterparty.name });
			expect(kinds.map((x) => x.title)).toContain(`Реквізит ${tag}`);
		});
		await desk.open();
		await test.step("форма контрагента показує блок «Додаткові реквізити» з новим реквізитом", async () => {
			await desk.open_form("Counterparty", counterparty.name);
			expect.soft(await page.evaluate(() => (frappe.get_meta("Counterparty").fields || []).some((f) => f.fieldname === "attribute_values")), "у картці контрагента є таблиця значень реквізитів — BUG KOM-10-1").toBe(true);
			await expect(desk.active(), "реквізит у формі — BUG KOM-10-1").toContainText(`Реквізит ${tag}`, { timeout: 5000 });
		});
		await test.step("у списку контрагентів можна відібрати за новим реквізитом", async () => {
			await desk.open_list("Counterparty");
			const fields = await page.evaluate(() => (frappe.get_meta("Counterparty").fields || []).map((f) => f.fieldname));
			expect(fields.some((f) => /attribute/.test(f)), "відбір за реквізитом — BUG KOM-10-1").toBe(true);
		});
	} finally {
		if (set && kind) await admin.update("Additional Attribute", set.name, { attributes: ((await admin.get_doc("Additional Attribute", set.name)).attributes || []).filter((x) => x.attribute_kind !== kind.name) }).catch(() => {});
		if (kind) await admin.delete("Additional Attribute Kind", kind.name).catch(() => {});
		if (counterparty) await admin.delete("Counterparty", counterparty.name).catch(() => {});
		await admin.update("HiveFirm Settings", "HiveFirm Settings", { use_additional_attributes: multi });
	}
});

test("KOM-11 Монітор керівника: показники грошей, боргів, продажів відповідають звітам", async ({ page, desk, api, admin, tag }) => {
	// BUG KOM-11-1: сторінка «Монітор керівника» показує суми у форматі «20,300.00», кількість замовлень як суму («₴ 8.00») і малює блоки віджетів кілька разів —
	// docs/тестування/дефекти/KOM-11-1.md
	test.fail(true, "BUG KOM-11-1");
	const { make_item, make_supplier, post_purchase_receipt } = require("../lib/data");
	const m = await M.money_refs(api);
	const first = `${today().slice(0, 8)}01`;
	const dashboard = async () => {
		const res = await admin.call("hivefirm.company.page.manager_dashboard.manager_dashboard.get_dashboard", { params: JSON.stringify({ period: "month", organization: m.organization }), refresh: 1 });
		return Object.fromEntries(res.widgets.map((w) => [w.id, w]));
	};
	const report = (name, filters) => admin.call("frappe.desk.query_report.run", { report_name: name, filters: { organization: m.organization, ...filters } });
	const before = await dashboard();

	// документи тесту: відвантаження 2×100 (виручка 200, борг 240), оплата 100 в касу, замовлення 3×50, прибуткова накладна 5×20 (борг постачальнику 120, запаси 100)
	const cash_box = await M.make_cash_box(admin, tag);
	const sale = await S.make_sale(api, tag, { stock: 5 });
	await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true });
	await M.post_cash_receipt(api, m, cash_box.name, sale.counterparty, [{ contract: sale.contract.name, amount: 100 }]);
	await S.make_order(api, sale, [{ qty: 3, price: 50 }]);
	const supplier = await make_supplier(api, tag);
	const item = await make_item(api, tag);
	await post_purchase_receipt(api, tag, supplier, [{ item: item.name, qty: 5, price: 20 }]);
	const after = await dashboard();
	const change = (widget, indicator) => Math.round((after[widget].indicators[indicator] - before[widget].indicators[indicator]) * 100) / 100;

	await test.step("гроші: залишок змінився на оплату 100 і дорівнює підсумку звіту «Залишки грошових коштів» на ту ж дату", async () => {
		expect(change("cash", "cash_balance"), "зміна залишку грошей").toBe(100);
		const total = (await report("Cash Balance Report", { period_from: first, period_to: today() })).result.find((x) => x.is_total);
		expect(after.cash.indicators.cash_balance, "віджет «Гроші» = звіт «Залишки грошових коштів»").toBe(total.closing);
	});
	await test.step("борги: покупці винні +140 (240 − 100), ми винні постачальнику +120", async () => {
		expect(change("receivables", "receivable_balance"), "борг покупців").toBe(140);
		expect(change("payables", "payable_balance"), "борг постачальникам").toBe(120);
		expect(after.receivables.rows.find((x) => x.counterparty === sale.counterparty.name)?.debt, "рядок покупця").toBe(140);
		expect(after.payables.rows.find((x) => x.counterparty === supplier.counterparty.name)?.debt, "рядок постачальника").toBe(120);
		expect(await M.customer_balance(api, sale.counterparty.name, "debt", sale.contract.name), "регістр «Розрахунки з покупцями»").toBe(140);
	});
	await test.step("продажі: виручка без ПДВ +200, кількість продажів +1; виручка дорівнює обороту звіту «Продажі» за період", async () => {
		expect(change("sales", "revenue"), "зміна виручки").toBe(200);
		expect(change("sales", "sales_count"), "кількість продажів").toBe(1);
		const rows = (await report("Sales Report", { date_from: first, date_to: today() })).result.filter((x) => x.kind === "group" && x.indent === 0);
		const turnover = Math.round(rows.reduce((s, x) => s + (x.amount || 0), 0) * 100) / 100;
		expect(after.sales.indicators.revenue, "віджет «Продажі» = звіт «Продажі» без ПДВ").toBe(turnover);
		expect(after.sales.indicators.avg_check, "середній чек = виручка / кількість").toBe(Math.round((after.sales.indicators.revenue / after.sales.indicators.sales_count) * 100) / 100);
	});
	await test.step("замовлення й запаси: відкритих замовлень +1, запаси в собівартості +220 (оприбуткування 5×40 − відвантаження 2×40 + закупівля 5×20)", async () => {
		expect(change("orders", "open_orders"), "відкриті замовлення").toBe(1);
		expect(change("stock", "stock_cost"), "запаси в собівартості").toBe(220);
	});
	await test.step("сторінка «Монітор керівника» у вікні: картки віджетів з числами", async () => {
		await desk.open();
		await desk.open_route(["manager-dashboard"]);
		for (const title of ["Гроші", "Нам винні (покупці)", "Ми винні (постачальникам)", "Продажі", "Замовлення покупців", "Запаси"]) await expect(desk.active(), `віджет «${title}»`).toContainText(title, { timeout: 20000 });
		const shown = (await desk.active().innerText()).replace(/[\s  ]+/g, " ");
		const money = (v) => v.toLocaleString("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).replace(/[\s  ]+/g, " ");
		expect.soft(shown, "суму виручки показано у форматі «# ##0,00» (docs: монітор-керівника.md, «Колонки») — BUG KOM-11-1").toContain(money(after.sales.indicators.revenue));
		expect.soft(shown, "кількість відкритих замовлень — ціле число «# ##0», не сума — BUG KOM-11-1").toContain(`Замовлення покупців ${after.orders.indicators.open_orders} станом на`);
		expect.soft(shown.split("Динаміка продажів").length - 1, "кожен віджет показано один раз — BUG KOM-11-1").toBe(1);
	});
});
