// Розділ 2 «Контрагенти» docs/тестування/сценарії-e2e.md (KNT-01…KNT-06).
// Очікування — з docs/контрагенти (контрагенти.md, договори-контрагентів.md, контактна-інформація.md, контактні-особи.md,
// досьє-контрагента.md, групи-доступу-контрагентів.md). Дані — через API з унікальним tag; контрагента, договір і контакти
// користувач вводить у формі, результат перевіряється на екрані і в записах.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs, make_counterparty, make_contract, edrpou, rnokpp, today } = require("../lib/data");
const S = require("../lib/sales");
const M = require("../lib/money");

// a code unique to the run: the check digit is right, the code is not used by any other record of the site
const unique_edrpou = () => edrpou(1000000 + Math.floor(Math.random() * 1999999));
const unique_rnokpp = () => rnokpp(100000000 + Math.floor(Math.random() * 800000000));

test.describe("KNT-01", () => {
// відхилений запис з помилкою перевірки — очікувана дія сценарію, сервер друкує її в консоль
test.use({ ignore_console: [/некоректний/] });

test("KNT-01 Новий контрагент-юрособа: перевірка ЄДРПОУ, попередження про дубль", async ({ page, desk, api, tag }) => {
	// BUG KNT-01-1: у формі контрагента немає поля «Код» (docs: видимий завжди, лише для читання) — docs/тестування/дефекти/KNT-01-1.md
	test.fail(true, "BUG KNT-01-1");
	const code = unique_edrpou();
	const first = await make_counterparty(api, `${tag}-1`, { edrpou: code });
	const name = `Контрагент ${tag}`;

	await desk.open();
	await test.step("нова картка: вид «Юридична особа», ознака «Покупець» за замовчуванням, код присвоюється при записі", async () => {
		await desk.new_form("Counterparty");
		expect(await desk.value("counterparty_kind")).toBe("legal_entity");
		expect(await desk.value("is_customer"), "новий контрагент за замовчуванням «Покупець»").toBe(1);
		await desk.fill("counterparty_name", name);
	});
	await test.step("ЄДРПОУ з неправильною контрольною цифрою: запис відхилено з повідомленням «некоректний»", async () => {
		const bad = code.slice(0, 7) + ((+code[7] + 1) % 10);
		await desk.fill("edrpou", bad);
		const res = await desk.try_write();
		expect(res.ok, "запис відхилено").toBeFalsy();
		expect(res.text).toContain(`Код ЄДРПОУ „${bad}“ некоректний`);
		await S.close_messages(page);
		expect(await page.evaluate(() => cur_frm.is_new()), "картку не записано").toBeTruthy();
	});
	await test.step("ЄДРПОУ з 7 цифр: теж відхилено (рівно 8 цифр)", async () => {
		await desk.fill("edrpou", code.slice(0, 7));
		const res = await desk.try_write();
		expect(res.ok, "запис відхилено").toBeFalsy();
		expect(res.text).toMatch(/Код ЄДРПОУ .* некоректний/);
		await S.close_messages(page);
		expect(await page.evaluate(() => cur_frm.is_new())).toBeTruthy();
	});
	await test.step("ЄДРПОУ вже є в іншого контрагента: попередження про дубль, запис не блокується", async () => {
		await desk.fill("edrpou", code);
		const res = await desk.try_write();
		expect(res.ok, "запис не заблоковано").toBeTruthy();
		expect(res.text).toContain(`Контрагент з таким кодом уже існує: „${first.counterparty_name}“`);
		await S.close_messages(page);
		await expect.poll(() => page.evaluate(() => !cur_frm.is_new() && !cur_frm.is_dirty()), { message: "картку записано попри дубль" }).toBeTruthy();
	});
	await test.step("запис: код присвоєно, повне найменування = найменування, ЄДРПОУ збережено", async () => {
		const doc = await api.get_doc("Counterparty", await desk.value("name"));
		expect(doc.code, "код — числовий рядок з провідними нулями").toMatch(/^\d{11}$/);
		expect(doc.full_name, "повне найменування за замовчуванням = найменування").toBe(name);
		expect(doc.edrpou).toBe(code);
		expect(doc.counterparty_kind).toBe("legal_entity");
		expect(await desk.value("code")).toBe(doc.code);
		await desk.close_all();
		await desk.open_form("Counterparty", doc.name);
		expect.soft(await desk.field("code").isVisible(), "код (лише для читання) видно в записаній картці — BUG KNT-01-1").toBeTruthy();
	});
	await test.step("збіг найменування з іншим елементом — попередження (без урахування регістру), запис не блокується", async () => {
		const res = await api.request("POST", "/api/resource/Counterparty", { counterparty_name: name.toUpperCase(), counterparty_kind: "legal_entity", is_customer: 1, edrpou: unique_edrpou() });
		expect(res._server_messages || "", "попередження про збіг найменування").toContain("уже існує (код");
	});
});
});

test.describe("KNT-02", () => {
	test.use({ ignore_console: [/некоректний/] });

	test("KNT-02 ФОП і фізособа: РНОКПП, вид контрагента", async ({ page, desk, api, tag }) => {
		// BUG KNT-02-1: підпис поля коду не змінюється за видом контрагента (docs: контрагенти.md:129) — docs/тестування/дефекти/KNT-02-1.md
		test.fail(true, "BUG KNT-02-1");
		const code = unique_rnokpp();
		await desk.open();
		await test.step("вид «Фізична особа — підприємець»: підпис поля коду змінюється на «РНОКПП» (docs: контрагенти.md, «Вид контрагента», «При зміні» 1)", async () => {
			await desk.new_form("Counterparty");
			await desk.fill("counterparty_name", `ФОП ${tag}`);
			await desk.select("counterparty_kind", "Фізична особа — підприємець");
			expect.soft((await desk.field("edrpou").locator("label").first().innerText()).trim(), "підпис поля коду для ФОП — «РНОКПП» — BUG KNT-02-1").toBe("РНОКПП");
		});
		await test.step("РНОКПП з 8 цифр і з неправильною контрольною цифрою відхиляється", async () => {
			await desk.fill("edrpou", "12345678");
			const short = await desk.try_write();
			expect(short.ok).toBeFalsy();
			expect(short.text).toContain("РНОКПП „12345678“ некоректний");
			await S.close_messages(page);
			const bad = code.slice(0, 9) + ((+code[9] + 1) % 10);
			await desk.fill("edrpou", bad);
			const wrong = await desk.try_write();
			expect(wrong.ok).toBeFalsy();
			expect(wrong.text).toContain(`РНОКПП „${bad}“ некоректний`);
			await S.close_messages(page);
		});
		await test.step("правильний РНОКПП: ФОП записано з видом «ФОП»", async () => {
			await desk.fill("edrpou", code);
			const ok = await desk.try_write();
			expect(ok.ok, `запис ФОП: ${ok.text}`).toBeTruthy();
			const doc = await api.get_doc("Counterparty", await desk.value("name"));
			expect(doc.counterparty_kind).toBe("sole_proprietor");
			expect(doc.edrpou).toBe(code);
		});
		await test.step("фізична особа: код порожній або РНОКПП; ЄДРПОУ з 8 цифр для фізособи недопустимий", async () => {
			const person = await api.insert({ doctype: "Counterparty", counterparty_name: `Особа ${tag}`, counterparty_kind: "individual", is_customer: 1 });
			expect(person.counterparty_kind).toBe("individual");
			expect(person.edrpou || "", "код фізособи може бути порожнім").toBe("");
			const err = await api.insert({ doctype: "Counterparty", counterparty_name: `Особа8 ${tag}`, counterparty_kind: "individual", is_customer: 1, edrpou: unique_edrpou() }).catch((e) => e.message);
			expect(err, "8 цифр для фізичної особи").toContain("РНОКПП");
			const with_code = await api.insert({ doctype: "Counterparty", counterparty_name: `Особа10 ${tag}`, counterparty_kind: "individual", is_customer: 1, edrpou: unique_rnokpp() });
			expect(with_code.edrpou).toHaveLength(10);
		});
		await test.step("юрособа з 10-цифровим РНОКПП відхиляється (для юрособи — 8 цифр ЄДРПОУ)", async () => {
			const err = await api.insert({ doctype: "Counterparty", counterparty_name: `Юр ${tag}`, counterparty_kind: "legal_entity", is_customer: 1, edrpou: unique_rnokpp() }).catch((e) => e.message);
			expect(err).toContain("Код ЄДРПОУ");
		});
		await test.step("ІПН: 10 або 12 цифр; некоректний відхиляється; ознака «хоча б одна» — покупець/постачальник/інше", async () => {
			const bad_itn = await api.insert({ doctype: "Counterparty", counterparty_name: `ІПН ${tag}`, counterparty_kind: "legal_entity", is_customer: 1, itn: "12345" }).catch((e) => e.message);
			expect(bad_itn).toContain("ІПН „12345“ некоректний");
			const none = await api.insert({ doctype: "Counterparty", counterparty_name: `Без ознак ${tag}`, counterparty_kind: "legal_entity", is_customer: 0, is_supplier: 0, is_other_party: 0 }).catch((e) => e.message);
			expect(none).toContain("Вкажіть, ким є контрагент: покупець, постачальник або інше");
		});
	});
});

test.describe("KNT-03", () => {
	test.use({ ignore_console: [/відʼємним|раніше дати договору/] });

	test("KNT-03 Договір з покупцем / постачальником: основний договір, вид цін, розрахунки за договором / за документами", async ({ page, desk, api, admin, tag }) => {
		// BUG KNT-03-1: форма документа не виконує «При зміні» контрагента — договір за А1 не підставляється — docs/тестування/дефекти/KNT-03-1.md
		test.fail(true, "BUG KNT-03-1");
		const r = await refs(api);
		const buyer = await make_counterparty(api, `${tag}-П`);
		const price_type = await admin.insert({ doctype: "Price Type", title: `Ціни ${tag}`, currency: "UAH", for_sale: 1 });
		let contract;

		await desk.open();
		await test.step("новий договір у формі: вид «З покупцем» за ознакою контрагента, дата — поточна, валюта UAH, розрахунки «За договором»", async () => {
			await desk.new_form("Counterparty Contract");
			await desk.fill_link("counterparty", buyer.counterparty_name);
			if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
			expect(await desk.value("contract_kind"), "вид за ознаками контрагента (лише покупець)").toBe("with_customer");
			expect(await desk.value("contract_date"), "дата договору за замовчуванням — поточна").toBe(today());
			expect(await desk.value("settlement_currency")).toBe("UAH");
			expect(await desk.value("settlement_mode"), "розрахунки за замовчуванням — «За договором»").toBe("by_contract");
		});
		await test.step("номер, строк оплати, ліміт і вид цін: договір записано, найменування за А1 «Договір № {номер} від {дата}»", async () => {
			await desk.fill("contract_number", "15/А");
			await desk.show_field("payment_term_days");
			await desk.fill("payment_term_days", 10);
			await desk.show_field("credit_limit");
			await desk.fill("credit_limit", 1000);
			await desk.show_field("price_type");
			await desk.fill_link("price_type", price_type.title);
			const saved = await desk.try_write();
			expect(saved.ok, `запис договору: ${saved.text}`).toBeTruthy();
			contract = await api.get_doc("Counterparty Contract", await desk.value("name"));
			const [y, m, d] = today().split("-");
			expect(contract.contract_name, "найменування за А1").toBe(`Договір № 15/А від ${d}.${m}.${y}`);
			expect([contract.payment_term_days, contract.credit_limit, contract.price_type]).toEqual([10, 1000, price_type.name]);
		});
		await test.step("перший договір контрагента стає основним; «Зробити основним» переносить ознаку на інший", async () => {
			expect((await api.get_doc("Counterparty", buyer.name)).main_contract, "основний договір — перший").toBe(contract.name);
			const second = await make_contract(api, buyer.name, r.organization, { contract_number: "2" });
			expect((await api.get_doc("Counterparty", buyer.name)).main_contract, "другий договір основним не стає").toBe(contract.name);
			await api.call("hivefirm.counterparties.contracts.make_main", { contract: second.name });
			expect((await api.get_doc("Counterparty", buyer.name)).main_contract).toBe(second.name);
			// А1 (контрагенти.md): новий документ продажу з цим контрагентом підставляє основний договір
			await desk.new_doc("Customer Order");
			if (!(await desk.value("organization"))) await desk.fill_link("organization", DATA.organization);
			await desk.fill_link("counterparty", buyer.counterparty_name);
			await desk.change("counterparty", null, async () => (await desk.value("contract")) === second.name);
			expect.soft(desk.missed || [], "форма не виконала «При зміні» контрагента — BUG KNT-03-1").toEqual([]);
			expect(await desk.value("contract"), "А1: договір документа за замовчуванням — основний").toBe(second.name);
		});
		await test.step("перевірки запису: від'ємні ліміт і строк оплати, строк дії раніше дати договору", async () => {
			const base = { doctype: "Counterparty Contract", counterparty: buyer.name, organization: r.organization, contract_kind: "with_customer", contract_date: "2026-01-01", settlement_currency: "UAH", settlement_mode: "by_contract" };
			expect(await api.insert({ ...base, credit_limit: -1 }).catch((e) => e.message)).toContain("Ліміт заборгованості не може бути відʼємним");
			expect(await api.insert({ ...base, payment_term_days: -1 }).catch((e) => e.message)).toContain("Строк оплати не може бути відʼємним");
			expect(await api.insert({ ...base, valid_until: "2025-12-31" }).catch((e) => e.message)).toContain("Строк дії договору не може бути раніше дати договору");
		});
		await test.step("договір з постачальником: ліміт і вид цін покупця очищуються сервером, вид цін контрагента — свій", async () => {
			const supplier = await make_counterparty(api, `${tag}-Ч`, { is_customer: 0, is_supplier: 1 });
			const cpt = await admin.insert({ doctype: "Counterparty Price Type", title: `Ціни постачальника ${tag}`, counterparty: supplier.name, currency: "UAH" });
			const sc = await api.insert({
				doctype: "Counterparty Contract", counterparty: supplier.name, organization: r.organization, contract_kind: "with_supplier", contract_date: "2026-01-01", settlement_currency: "UAH",
				settlement_mode: "by_documents", credit_limit: 500, price_type: price_type.name, counterparty_price_type: cpt.name,
			});
			expect([sc.credit_limit, sc.price_type || null, sc.counterparty_price_type, sc.settlement_mode]).toEqual([0, null, cpt.name, "by_documents"]);
			const foreign = await api.insert({ ...{ doctype: "Counterparty Contract", counterparty: buyer.name, organization: r.organization, contract_kind: "with_supplier", contract_date: "2026-01-01", settlement_currency: "UAH", settlement_mode: "by_contract" }, counterparty_price_type: cpt.name }).catch((e) => e.message);
			expect(foreign, "вид цін чужого контрагента").toContain("не належить контрагенту");
		});
		await test.step("розрахунки «за договором» / «за документами»: рух регістра прив'язується до договору або до документа", async () => {
			const by_contract = await S.make_sale(api, `${tag}-Д`, { stock: 10 });
			const by_documents = await S.make_sale(api, `${tag}-Ф`, { stock: 10, contract: { settlement_mode: "by_documents" } });
			const s1 = await S.make_shipment(api, by_contract, [{ qty: 1, price: 100 }], { post: true });
			const s2 = await S.make_shipment(api, by_documents, [{ qty: 1, price: 100 }], { post: true });
			const rows = (sale) => api.list("Customer Settlements", { filters: { counterparty: sale.counterparty.name, settlement_type: "debt" }, fields: ["contract", "settlement_document", "amount"] });
			const a = await rows(by_contract);
			expect(a.map((x) => x.contract), "борг за договором").toEqual([by_contract.contract.name]);
			expect(a.every((x) => !x.settlement_document), "за договором борг не розбито за документами").toBeTruthy();
			const b = await rows(by_documents);
			expect(b.map((x) => x.settlement_document), "за документами борг прив'язано до накладної").toEqual([s2.name]);
			expect(s1.name).not.toBe(s2.name);
		});
	});
});

test.describe("KNT-04", () => {
	test.use({ ignore_console: [/Некоректна адреса|може бути лише один|не можна|майбутньому/] });

	test("KNT-04 Контактні особи й контактна інформація: телефони, e-mail, адреси", async ({ page, desk, api, tag }) => {
		test.fail(true, "BUG KNT-04-1");
		test.fail(true, "BUG KNT-04-2");
		const rows = [
			{ kind: "work_phone", phone_country_code: "+38", phone_area_code: "044", phone_number: "1234567" },
			{ kind: "email", presentation: `info-${tag.toLowerCase()}@example.com` },
			{ kind: "legal_address", city: "Київ", street: "Хрещатик", building: "1" },
			{ kind: "actual_address", city: "Львів", street: "Зелена", building: "5", apartment: "7" },
		];
		const cp = await make_counterparty(api, tag, { edrpou: unique_edrpou(), contact_info: rows });

		await test.step("запис контрагента з контактною інформацією: подання телефону й адрес складаються зі складових, основні значення розраховуються", async () => {
			const info = await api.list("Contact Info", { filters: { owner_type: "counterparty", owner: cp.name }, fields: ["line_no", "kind", "type", "presentation", "phone_digits"], order_by: "line_no asc" });
			expect(info.map((x) => [x.line_no, x.kind, x.type])).toEqual([[1, "work_phone", "phone"], [2, "email", "email"], [3, "legal_address", "address"], [4, "actual_address", "address"]]);
			expect(info[0].presentation, "телефон за складовими").toBe("+38 (044) 123-45-67");
			expect(info[0].phone_digits).toBe("380441234567");
			expect(info[2].presentation, "адреса за складовими").toBe("м. Київ, вул. Хрещатик, буд. 1");
			expect(info[3].presentation).toBe("м. Львів, вул. Зелена, буд. 5, оф. 7");
			const doc = await api.get_doc("Counterparty", cp.name);
			expect([doc.main_phone, doc.main_email, doc.legal_address], "розрахункові поля картки").toEqual(["+38 (044) 123-45-67", rows[1].presentation, "м. Київ, вул. Хрещатик, буд. 1"]);
		});
		await test.step("картка в формі показує основні телефон, e-mail і юридичну адресу", async () => {
			await desk.open();
			await desk.open_form("Counterparty", cp.name);
			expect([await desk.value("main_phone"), await desk.value("main_email"), await desk.value("legal_address")]).toEqual(["+38 (044) 123-45-67", rows[1].presentation, "м. Київ, вул. Хрещатик, буд. 1"]);
			const text = await desk.active().innerText();
			expect(text, "телефон видно в картці").toContain("+38 (044) 123-45-67");
			expect(text, "e-mail видно в картці").toContain(rows[1].presentation);
		});
		await test.step("швидкий пошук контрагента за телефоном і e-mail", async () => {
			const by_phone = await api.call("hivefirm.counterparties.api.search_counterparties", { text: "0441234567" });
			expect(by_phone, "пошук за телефоном").toContain(cp.name);
			const by_mail = await api.call("hivefirm.counterparties.api.search_counterparties", { text: rows[1].presentation });
			expect(by_mail, "пошук за e-mail").toEqual([cp.name]);
		});
		await test.step("перевірки: некоректний e-mail, другий рядок «Юридична адреса», контактна інформація групи", async () => {
			const bad = await api.update("Counterparty", cp.name, { contact_info: [{ kind: "email", presentation: "не-пошта" }] }).catch((e) => e.message);
			expect(bad).toContain("Некоректна адреса електронної пошти „не-пошта“");
			const two = await api.update("Counterparty", cp.name, { contact_info: [{ kind: "legal_address", presentation: "а" }, { kind: "legal_address", presentation: "б" }] }).catch((e) => e.message);
			expect(two).toContain("Вид „Юридична адреса“ може бути лише один");
			expect((await api.get_doc("Counterparty", cp.name)).main_phone, "відхилений запис не змінив збережене").toBe("+38 (044) 123-45-67");
			const group = await api.insert({ doctype: "Counterparty", counterparty_name: `Група ${tag}`, is_group: 1, contact_info: [{ kind: "work_phone", presentation: "123" }] }).catch((e) => e.message);
			// BUG KNT-04-1: запис групи з контактною інформацією мовчки відкидає її замість помилки — docs/тестування/дефекти/KNT-04-1.md
			expect.soft(typeof group === "string" ? group : "записано без помилки", "для групи контактну інформацію вводити не можна — BUG KNT-04-1").toContain("Для групи контактну інформацію вводити не можна");
		});
		await test.step("контактні особи: перша з телефоном; основною стає остання встановлена, попередня скидається; дата народження не в майбутньому", async () => {
			const first = await api.insert({ doctype: "Contact Person", contact_name: `Іваненко ${tag}`, counterparty: cp.name, contact_role: "director", position: "Директор", is_main: 1 });
			const second = await api.insert({
				doctype: "Contact Person", contact_name: `Петренко ${tag}`, counterparty: cp.name, contact_role: "chief_accountant", is_main: 1,
				contact_info: [{ kind: "mobile_phone", phone_country_code: "+38", phone_area_code: "050", phone_number: "7654321" }, { kind: "email", presentation: `p-${tag.toLowerCase()}@example.com` }],
			});
			expect(second.main_phone, "телефон особи").toBe("+38 (050) 765-43-21");
			expect(second.main_email).toBe(`p-${tag.toLowerCase()}@example.com`);
			expect((await api.get_doc("Contact Person", first.name)).is_main, "основною може бути лише одна особа").toBe(0);
			expect((await api.get_doc("Contact Person", second.name)).is_main).toBe(1);
			const future = await api.insert({ doctype: "Contact Person", contact_name: `Майбутній ${tag}`, counterparty: cp.name, birth_date: "2999-01-01" }).catch((e) => e.message);
			expect(future).toContain("Дата народження не може бути в майбутньому");
		});
		await test.step("вкладка «Контактні особи» картки показує особи контрагента", async () => {
			// BUG KNT-04-2: форма контрагента без вкладок «Договори», «Контактні особи», «Банківські рахунки» (docs: контрагенти.md:286) — docs/тестування/дефекти/KNT-04-2.md
			await desk.close_all();
			await desk.open_form("Counterparty", cp.name);
			const tab = desk.active().getByRole("tab", { name: "Контактні особи" }).filter({ visible: true });
			expect.soft(await tab.count(), "у формі контрагента є вкладка «Контактні особи» — BUG KNT-04-2").toBeGreaterThan(0);
			if (await tab.count()) {
				await tab.first().click();
				await expect(desk.active()).toContainText(`Петренко ${tag}`);
				await expect(desk.active()).toContainText(`Іваненко ${tag}`);
			}
		});
	});
});

test("KNT-05 Досьє контрагента: борг, продажі, замовлення збігаються з документами", async ({ page, desk, api, admin, tag }) => {
	// BUG KNT-05-1: вікно звіту «Досьє контрагента» без розділів (лише заголовок) і з JS-помилкою «frappe.get_route_options is not a function» (UI-014) — docs/тестування/дефекти/KNT-05-1.md
	test.fail(true, "BUG KNT-05-1");
	const sale = await S.make_sale(api, tag, { stock: 20 });
	const m = await M.money_refs(api);
	const cash_box = await M.make_cash_box(admin, tag);
	// документи: відвантаження 2×100 і 1×100 (з ПДВ 240 + 120), оплата 100, незавершене замовлення 3×50 (з ПДВ 180)
	await S.make_shipment(api, sale, [{ qty: 2, price: 100 }], { post: true });
	await S.make_shipment(api, sale, [{ qty: 1, price: 100 }], { post: true });
	await M.post_cash_receipt(api, m, cash_box.name, sale.counterparty, [{ contract: sale.contract.name, amount: 100 }]);
	const order = await S.make_order(api, sale, [{ qty: 3, price: 50 }]);
	const filters = { counterparty: sale.counterparty.name, date_from: `${today().slice(0, 4)}-01-01`, date_to: today(), sections: "general\nsettlements\nsales\nopen_orders\ncontracts" };
	const sections = async (extra = {}) => {
		const res = await api.call("frappe.desk.query_report.run", { report_name: "Counterparty Dossier", filters: { ...filters, ...extra } });
		return Object.fromEntries((res.skip_total_row || []).map((x) => [x.id, x]));
	};

	await test.step("взаєморозрахунки досьє = регістр «Розрахунки з покупцями»: борг 240 + 120 − 100 = 260", async () => {
		const debt = await M.customer_balance(api, sale.counterparty.name, "debt", sale.contract.name);
		expect(debt, "регістр: борг за договором").toBe(260);
		const row = (await sections()).settlements.rows.find((x) => x.s_contract === sale.contract.name);
		expect(row, "рядок договору в розділі «Взаєморозрахунки»").toBeTruthy();
		expect([row.s_cust_debt, row.s_cust_advance, row.s_they_owe, row.s_we_owe], "борг покупця, аванс, нам винні, ми винні").toEqual([debt, 0, debt, 0]);
	});
	await test.step("продажі досьє = регістр «Продажі» (без ПДВ 300, ПДВ 60)", async () => {
		const amount = await M.register_sum(api, "Sales Register", { counterparty: sale.counterparty.name }, "amount");
		expect(amount).toBe(300);
		const total = (await sections()).sales.totals;
		expect([total.sa_amount, total.sa_vat], "підсумок розділу «Продажі»").toEqual([amount, 60]);
	});
	await test.step("незавершені замовлення: замовлення покупця з сумою 180 і невиконаними позиціями", async () => {
		const rows = (await sections()).open_orders.rows;
		expect(rows.map((x) => x.o_doc), "рівно одне незавершене замовлення").toEqual([order.name]);
		expect([rows[0].o_amount, rows[0].o_open_lines]).toEqual([180, 1]);
	});
	await test.step("договори: єдиний, основний; «Перевірка правильності» не знаходить розбіжностей", async () => {
		const contracts = (await sections()).contracts.rows;
		expect(contracts.map((x) => [x.k_name, x.k_is_main])).toEqual([[sale.contract.name, true]]);
		const found = await api.call("hivefirm.counterparties.dossier.run_verify", { filters: JSON.stringify(filters) });
		expect(found, "перевірка правильності").toEqual([]);
	});
	await test.step("відбір за іншим договором: розділи показують лише його (порожньо для чужого періоду)", async () => {
		const empty = await sections({ date_from: "2020-01-01", date_to: "2020-12-31" });
		expect(empty.sales.rows, "за 2020 рік продажів немає").toEqual([]);
	});
	await desk.open();
	await test.step("звіт «Досьє контрагента» у вікні: заголовок з контрагентом і періодом; розділи за вибраними", async () => {
		const rows = await desk.report("Counterparty Dossier", filters);
		expect.soft(rows.map((x) => x.section), "розділи досьє показано у вікні звіту — BUG KNT-05-1").toEqual(["Загальні відомості", "Взаєморозрахунки", "Продажі", "Незавершені замовлення", "Договори"]);
		await expect(desk.active()).toContainText(sale.counterparty.counterparty_name);
	});
	await test.step("команда «Досьє» картки контрагента відкриває звіт цього контрагента", async () => {
		await desk.close_all();
		await desk.open_form("Counterparty", sale.counterparty.name);
		const head = desk.active().locator(".page-head");
		const command = () => head.getByRole("button", { name: "Досьє", exact: true }).or(page.getByRole("menuitem", { name: "Досьє", exact: true })).filter({ visible: true });
		if (!(await command().count())) await head.getByRole("button", { name: "Меню" }).or(head.locator("button.menu-btn-group-btn, .menu-btn")).filter({ visible: true }).first().click().catch(() => {});
		const found = await command().count();
		expect.soft(found, "у картці контрагента є команда «Досьє» — BUG KNT-05-1").toBeGreaterThan(0);
		if (!found) return;
		await command().first().click();
		await expect(page.locator('.bo-win.is-active[data-key^="query-report/Counterparty Dossier"]')).toBeVisible();
		await desk.idle();
		await expect(desk.active()).toContainText(sale.counterparty.counterparty_name);
	});
});

test("KNT-06 Групи доступу контрагентів: менеджер бачить лише своїх", async ({ page, desk, api, admin, tag }) => {
	// BUG KNT-06-1: швидкий пошук контрагентів (search_counterparties) віддає менеджеру контрагентів чужої групи доступу — docs/тестування/дефекти/KNT-06-1.md
	test.fail(true, "BUG KNT-06-1");
	const mail = `e2e-acc-${tag.toLowerCase()}@hivefirm.test`;
	const mine = await admin.insert({ doctype: "Counterparty Access Group", access_group_name: `Київ ${tag}` });
	const other = await admin.insert({ doctype: "Counterparty Access Group", access_group_name: `Львів ${tag}` });
	const own = await make_counterparty(api, `${tag}-своя`, { access_group: mine.name });
	const foreign = await make_counterparty(api, `${tag}-чужа`, { access_group: other.name });
	const free = await make_counterparty(api, `${tag}-вільна`);
	const r = await refs(api);
	const foreign_contract = await make_contract(api, foreign.name, r.organization);
	const manager = await S.user_with_roles(admin, mail, ["Менеджер з продажу"]);
	const permission = await admin.insert({ doctype: "User Permission", user: mail, allow: "Counterparty Access Group", for_value: mine.name });
	try {
		await test.step("менеджер з групою «Київ»: бачить контрагентів своєї групи й без групи, не бачить групи «Львів»", async () => {
			const names = (await manager.list("Counterparty", { filters: { counterparty_name: ["like", `%${tag}%`] }, fields: ["name"] })).map((x) => x.name);
			expect(names.sort()).toEqual([own.name, free.name].sort());
		});
		await test.step("прямий доступ до чужого контрагента, його договору й пошук — заборонено", async () => {
			expect(await manager.get_doc("Counterparty", foreign.name).catch((e) => e.status), "картка чужого контрагента").toBe(403);
			expect(await manager.get_doc("Counterparty Contract", foreign_contract.name).catch((e) => e.status), "договір чужого контрагента").toBe(403);
			const found = await manager.call("hivefirm.counterparties.api.search_counterparties", { text: foreign.counterparty_name });
			expect.soft(found, "швидкий пошук не показує чужого контрагента — BUG KNT-06-1").not.toContain(foreign.name);
			const cp_list = await manager.call("hivefirm.counterparties.api.counterparty_list", {});
			expect(cp_list.map((x) => x.name), "список контрагентів").not.toContain(foreign.name);
		});
		await test.step("менеджер не змінює групу доступу контрагента (право лише в Керівника й Адміністратора)", async () => {
			const res = await manager.update("Counterparty", own.name, { access_group: other.name }).catch((e) => e.status);
			expect(res, "зміна групи доступу менеджером заборонена").toBe(403);
		});
		await test.step("адміністратор бачить усіх; у списку контрагентів відбір за групою доступу показує її контрагентів", async () => {
			const all = (await admin.list("Counterparty", { filters: { counterparty_name: ["like", `%${tag}%`] }, fields: ["name"] })).map((x) => x.name);
			expect(all.sort()).toEqual([own.name, foreign.name, free.name].sort());
			await desk.open();
			await desk.open_list("Counterparty");
			await desk.list_filter("counterparty_name", tag);
			await expect(desk.list_rows()).toHaveCount(3);
		});
	} finally {
		await admin.delete("User Permission", permission.name).catch(() => {});
	}
});
