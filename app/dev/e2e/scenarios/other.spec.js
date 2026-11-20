// Розділ 14 «Інші підсистеми» docs/тестування/сценарії-e2e.md (ROZ-01, CRM-01, CRM-02, VYR-01, ROB-01, BUD-01).
// Очікування — з docs/роздріб, docs/crm, docs/виробництво, docs/роботи-і-послуги, docs/бюджетування. Дані — через API з унікальним tag;
// функціональна опція підсистеми вмикається Адміністратором на час сценарію. Роздріб — з емулятором ПРРО, без справжньої фіскалізації.
const { test, expect } = require("../lib/fixtures");
const { DATA, refs, make_item } = require("../lib/data");
const O = require("../lib/other");
const S = require("../lib/sales");

const sum = (rows, f = "amount") => Math.round(rows.reduce((t, x) => t + Number(x[f] || 0), 0) * 100) / 100;

test("ROZ-01 Роздріб: зміна, чек, повернення по чеку, внесення/видача, звіт про роздрібні продажі", async ({ page, desk, api, admin, tag }) => {
	// BUG ROZ-01-1: відкриття зміни падає: «'super' object has no attribute 'validate'» (POS Shift.validate) — docs/тестування/дефекти/ROZ-01-1.md
	test.fail(true, "BUG ROZ-01-1");
	test.fail(true, "BUG ROZ-01-2");
	test.fail(true, "BUG ROZ-01-3");
	test.fail(true, "BUG ROZ-01-4");
	test.fail(true, "BUG ROZ-01-5");
	await O.with_options(admin, { use_retail: 1 }, async () => {
		const me = DATA && "e2e@hivefirm.test";
		const x = await O.make_retail(admin, tag, me);
		const { r, register, store, customer, contract, vat0 } = x;
		const item = await make_item(api, tag, { vat_rate: vat0 });

		// відкриття зміни (зміна.md, А1): документ з'являється лише після відповіді провайдера (емулятор)
		const opened = await api.call("hivefirm.retail.shift_service.open_shift", { pos_register: register.name }).then((v) => v, (e) => ({ error: e.message }));
		expect.soft(opened.error, "BUG ROZ-01-1: зміну відкрито").toBeUndefined();
		if (opened.error) return;
		const shift = await api.get_doc("POS Shift", opened.name);
		expect(shift).toMatchObject({ shift_state: "open", pos_register: register.name, cashier: me, opening_cash: 0 });
		expect(shift.shift_id, "номер зміни у провайдера").toBeTruthy();
		await desk.open();
		// BUG ROZ-01-5: форма зміни не відкривається: TypeError «reading 'fieldtype'» у консолі — docs/тестування/дефекти/ROZ-01-5.md
		const shown = await desk.open_form("POS Shift", shift.name).then(() => true, () => false);
		expect.soft(shown, "BUG ROZ-01-5: форма зміни відкривається").toBe(true);
		if (shown) expect(await desk.value("shift_state"), "форма зміни: стан «Відкрита»").toBe("open");

		const stamp = { posting_date: shift.posting_date, posting_time: shift.posting_time };
		const base = { organization: r.organization, pos_register: register.name, shift: shift.name, cashier: me };

		// службове внесення 500: Прихід у «Гроші в касах РРО», Видаток з каси організації (службове-внесення-видача.md)
		const service_in = await api.submit({ doctype: "POS Cash Movement", ...stamp, ...base, operation_kind: "service_in", cash_box: r.cash_box, counterparty_kind: "cash_box", amount: 500, currency: "UAH", receipt_status: "fiscalized" });
		expect(await S.movements(api, "POS Cash Register", { registrar: service_in.name }), "внесення: Прихід у касу РРО").toMatchObject([{ amount: 500, direction: "receipt", movement_kind: "service_in" }]);
		expect(sum(await S.movements(api, "Cash Balance", { registrar: service_in.name }), "amount_currency"), "внесення: Видаток з каси організації").toBe(-500);

		// чек 2 × 120 (ціни з ПДВ; організація не платник ПДВ) готівкою, решта 60; фіскалізація емулятором (чек.md, А4)
		const receipt = await api.insert({
			doctype: "POS Receipt", ...stamp, receipt_uid: `uid-${tag}`, ...base, store: store.name, warehouse: store.name, receipt_status: "draft", counterparty: customer, contract: contract.name,
			price_type: x.price_type.name, currency: "UAH", vat_taxation: "not_taxable", amount_includes_vat: 1, business_line: x.register.business_line, fiscal_mode: "online", cash_received: 300, change: 60, document_amount: 240, vat_amount: 0,
			inventory: [{ item: item.name, qty: 2, uom: r.uom, conversion_factor: 1, price: 120, amount: 240, vat_rate: vat0, vat_amount: 0, total: 240 }], payments: [{ payment_kind: "cash", amount: 240 }],
		});
		// BUG ROZ-01-2: фіскалізація чека падає: документ блокується командою і не зберігається — docs/тестування/дефекти/ROZ-01-2.md
		const fiscal = await api.call("hivefirm.retail.fiscalization.fiscalize", { receipt: receipt.name }).then((v) => v, (e) => ({ error: e.message }));
		expect.soft(fiscal.error, "BUG ROZ-01-2: чек фіскалізовано").toBeUndefined();
		if (fiscal.error) return;
		const fiscalized = await api.get_doc("POS Receipt", receipt.name);
		expect(fiscalized).toMatchObject({ receipt_status: "fiscalized", docstatus: 1, fiscal_mode: "online" });
		expect(fiscalized.fiscal_code, "фіскальний код від провайдера").toBeTruthy();
		expect(await S.movements(api, "POS Cash Register", { registrar: receipt.name }), "чек: Прихід готівки мінус решта").toMatchObject([{ amount: 240, direction: "receipt", movement_kind: "sale" }]);
		expect(await S.movements(api, "Sales Register", { registrar: receipt.name }), "чек: Продажі +2 на 240").toMatchObject([{ qty: 2, amount: 240, vat_amount: 0 }]);
		expect(await S.balance(api, "Stock", { registrar: receipt.name, item: item.name }), "чек: Видаток запасів −2").toBe(-2);

		// повернення 1 одиниці по чеку готівкою: сторно продажів, Видаток готівки, Прихід запасів (повернення-по-чеку.md)
		const ret = await api.submit({
			doctype: "POS Return", ...stamp, receipt_uid: `ret-${tag}`, receipt: receipt.name, ...base, warehouse: store.name, reason: "Брак", receipt_status: "fiscalized", fiscal_code: `RET-${tag}`, fiscal_mode: "online",
			counterparty: customer, contract: contract.name, currency: "UAH", document_amount: 120, vat_amount: 0,
			inventory: [{ receipt_row: 1, item: item.name, qty: 1, uom: r.uom, conversion_factor: 1, price: 120, amount: 120, vat_rate: vat0, vat_amount: 0, total: 120, restock: 1 }], payments: [{ payment_kind: "cash", amount: 120 }],
		});
		expect(await S.movements(api, "POS Cash Register", { registrar: ret.name }), "повернення: Видаток готівки").toMatchObject([{ amount: -120, direction: "expense", movement_kind: "return" }]);
		expect(await S.movements(api, "Sales Register", { registrar: ret.name }), "повернення: сторно продажів").toMatchObject([{ qty: -1, amount: -120 }]);
		expect(await S.balance(api, "Stock", { registrar: ret.name, item: item.name }), "повернення: Прихід запасів +1").toBe(1);

		// службова видача (інкасація) 100
		const service_out = await api.submit({ doctype: "POS Cash Movement", ...stamp, ...base, operation_kind: "service_out", cash_box: r.cash_box, counterparty_kind: "cash_box", amount: 100, currency: "UAH", receipt_status: "fiscalized" });
		expect(await S.movements(api, "POS Cash Register", { registrar: service_out.name }), "видача: Видаток із каси РРО").toMatchObject([{ amount: -100, direction: "expense", movement_kind: "service_out" }]);

		// залишок готівки каси РРО: 500 + 240 − 120 − 100 = 520
		expect(await S.balance(api, "POS Cash Register", { pos_register: register.name }, "amount"), "гроші в касі РРО").toBe(520);

		// закриття зміни: Z-звіт провайдера, стан «Закрита», розрахунок готівки за формулою зміна.md
		const closed = await api.call("hivefirm.retail.shift_service.close_shift", { shift: shift.name, counted_cash: 520 });
		const after = await api.get_doc("POS Shift", shift.name);
		expect(after.shift_state).toBe("closed");
		expect(after.z_report_no, "номер Z-звіту").toBeTruthy();
		expect(after.sell_cash, "Z-звіт: продажі готівкою").toBe(240);
		expect(after.expected_cash, "expected_cash = opening_cash + sell_cash − return_cash + service_in − service_out").toBe(after.opening_cash + after.sell_cash - after.return_cash + after.service_in - after.service_out);
		expect(after.cash_difference, "cash_difference = counted_cash − expected_cash").toBe(after.counted_cash - after.expected_cash);
		expect(closed.z_report_no).toBe(after.z_report_no);

		// звіт про роздрібні продажі створюється при закритті зміни (звіт-про-роздрібні-продажі.md, А1)
		// BUG ROZ-01-3: при закритті зміни звіт не створюється (модуль звіту ще не побудований) — docs/тестування/дефекти/ROZ-01-3.md
		const reports = await api.list("Retail Sales Report Doc", { filters: { shift: shift.name }, fields: ["name", "sales_cash", "returns_total", "docstatus"] });
		expect.soft(reports, "BUG ROZ-01-3: звіт про роздрібні продажі зміни створено і проведено").toHaveLength(1);

		// звіт «Роздрібні продажі» за зміну: чеків 1, продано на 240, повернень на 120 (звіт-роздрібні-продажі.md)
		// BUG ROZ-01-4: звіт лише каркас — колонки й дані порожні — docs/тестування/дефекти/ROZ-01-4.md
		const rows = await desk.report("Retail Sales Report", { organization: r.organization, date_from: stamp.posting_date, date_to: stamp.posting_date, pos_register: register.name });
		const total = rows.find((x) => x.receipts_count !== undefined) || {};
		expect.soft(total, "BUG ROZ-01-4: звіт «Роздрібні продажі» показує чек і суму продажу").toMatchObject({ receipts_count: 1, amount: 240 });
		expect.soft(total.returns_amount, "BUG ROZ-01-4: звіт показує повернення на 120").toBe(120);
	});
});

test("CRM-01 Лід → подія → замовлення, воронка продажів", async ({ page, desk, api, admin, tag }) => {
	// BUG CRM-01-1: предвизначені етапи воронки («Новий», «Виграно», «Втрачено») не створені — docs/тестування/дефекти/CRM-01-1.md
	// BUG CRM-01-2: виконана подія не переводить ліда «Новий» → «В роботі» (А3) — docs/тестування/дефекти/CRM-01-2.md
	// BUG CRM-01-3: звіт «Воронка продажів» не будує рядків — docs/тестування/дефекти/CRM-01-3.md
	test.fail(true, "BUG CRM-01-1");
	test.fail(true, "BUG CRM-01-2");
	test.fail(true, "BUG CRM-01-3");
	const Z = require("../lib/zar");
	await O.with_options(admin, { use_crm: 1 }, async () => {
		// етапи воронки: «Новий», «Виграно», «Втрачено» — предвизначені (етапи-воронки.md, «Структура»)
		const predefined = await api.list("Lead Stage", { fields: ["title", "stage_kind"] });
		const has = (title, kind) => predefined.some((x) => x.title === title && x.stage_kind === kind);
		expect.soft([has("Новий", "open"), has("Виграно", "won"), has("Втрачено", "lost")], "BUG CRM-01-1: предвизначені етапи «Новий», «Виграно», «Втрачено» існують").toEqual([true, true, true]);
		await O.ensure_stages(admin);

		const owner = (await Z.make_staff(api, tag, { salary: 0 })).employee;
		const source = await api.insert({ doctype: "Lead Source", title: `Джерело ${tag}`, code: `S${tag.slice(-6)}`, monthly_cost: 1000 });
		const lead = await api.insert({ doctype: "Lead", lead_name: `Лід ${tag}`, is_company: 1, contact_name: "Іван Петренко", main_phone: "+380501234567", main_email: `${tag.toLowerCase()}@example.com`, source: source.name, stage: "Новий", responsible: owner.name, expected_amount: 50000 });

		await test.step("новий лід: етап «Новий», стан «Новий», перший запис у регістрі воронки", async () => {
			expect(lead).toMatchObject({ stage: "Новий", status: "new", responsible: owner.name, expected_amount: 50000, source: source.name });
			const history = await api.list("Lead Stage Register", { filters: { lead: lead.name }, fields: ["stage", "previous_stage", "status", "expected_amount", "source", "responsible"], order_by: "period asc" });
			expect(history, "регістр воронки: один запис «Новий»").toEqual([{ stage: "Новий", previous_stage: null, status: "new", expected_amount: 50000, source: source.name, responsible: owner.name }]);
		});

		await test.step("подія «дзвінок» виконана: лід «В роботі» (А3), остання активність оновлена", async () => {
			const event = await api.insert({ doctype: "CRM Event", subject: "Дзвінок", event_kind: "call", direction: "outgoing", state: "planned", start_at: "2099-12-01 10:00:00", end_at: "2099-12-01 10:15:00", lead: lead.name, responsible: owner.name });
			await api.update("CRM Event", event.name, { state: "done", result: "Зацікавлений, чекає пропозицію" });
			const now = await api.get_doc("Lead", lead.name);
			expect.soft(now.status, "BUG CRM-01-2: після виконаної події стан ліда «В роботі»").toBe("in_progress");
		});

		await test.step("«Кваліфікувати», потім «Перетворити на контрагента»: контрагент-покупець, етап «Виграно»", async () => {
			expect(await api.call("hivefirm.crm.doctype.lead.lead.set_state", { lead: lead.name, command: "qualify" })).toBe("qualified");
			const counterparty = await api.call("hivefirm.crm.doctype.lead.lead.convert_to_counterparty", { lead: lead.name });
			const converted = await api.get_doc("Lead", lead.name);
			expect(converted).toMatchObject({ status: "converted", stage: "Виграно", counterparty });
			expect(converted.converted_on, "дата перетворення").toBeTruthy();
			const cp = await api.get_doc("Counterparty", counterparty);
			expect(cp, "контрагент на підставі ліда (А2): найменування, юрособа, покупець, відповідальний, джерело").toMatchObject({ counterparty_name: lead.lead_name, counterparty_kind: "legal_entity", is_customer: 1, responsible: owner.name, lead_source: source.name });
			const history = await api.list("Lead Stage Register", { filters: { lead: lead.name }, fields: ["stage", "previous_stage", "status"], order_by: "period asc" });
			expect(history.at(-1), "останній запис регістру: перехід на «Виграно»").toEqual({ stage: "Виграно", previous_stage: "Новий", status: "converted" });

			// замовлення покупця перетвореного контрагента
			const { order } = await O.make_order_for(api, tag, counterparty);
			expect(order.docstatus).toBe(1);
			expect(order.counterparty).toBe(counterparty);
		});

		await test.step("звіт «Воронка продажів»: ліди за етапами, конверсія", async () => {
			await desk.open();
			const rows = await desk.report("Sales Funnel", { date_from: "2026-01-01", date_to: "2099-12-31", responsible: owner.name });
			const stage = (name) => rows.find((x) => x.stage === name);
			// BUG CRM-01-3: звіт порожній — docs/crm/звіт-воронка-продажів.md
			expect.soft(stage("Новий"), "BUG CRM-01-3: «Новий»: увійшло 1, перейшло далі 1").toMatchObject({ entered: 1, passed: 1 });
			expect.soft(stage("Виграно"), "BUG CRM-01-3: «Виграно»: увійшло 1, конверсія від початку 100 %").toMatchObject({ entered: 1, conv_start: 100 });
		});
	});
});

test("CRM-02 Розсилка, відмова від розсилок", async ({ page, desk, api, admin, tag }) => {
	// BUG CRM-02-1: команди розсилки («Сформувати», «Запланувати», «Надіслати») не реалізовані — адресати не формуються, відписані не пропускаються — docs/тестування/дефекти/CRM-02-1.md
	test.fail(true, "BUG CRM-02-1");
	test.fail(true, "BUG CRM-02-2");
	const Z = require("../lib/zar");
	await O.with_options(admin, { use_crm: 1, use_mailings: 1 }, async () => {
		const r = await refs(api);
		const owner = (await Z.make_staff(api, tag, { salary: 0 })).employee;
		// канал SMS у тестовому режимі: нічого не надсилається (канал e-mail потребує досяжного SMTP-сервера)
		const channel = await admin.insert({ doctype: "Mailing Channel Setting", title: `СМС ${tag}`, organization: r.organization, channel: "sms", test_mode: 1, gateway_provider: "e2e", api_key: "e2e-test-key", api_url: "https://sms.e2e.invalid/api", default_sender: "HiveFirm", batch_size: 50, batch_pause: 1 });
		const digits = String(Math.floor(Math.random() * 9e7) + 1e7);
		const phone = `+38050${digits.slice(0, 7)}`;
		const typed = `050-${digits.slice(0, 3)}-${digits.slice(3, 5)}-${digits.slice(5, 7)}`;

		await desk.open();
		await test.step("відмова від розсилок вручну: номер нормалізується до +380…, джерело «Вручну»", async () => {
			await desk.new_doc("Mailing Opt Out");
			await desk.fill("address", typed);
			await desk.model_set({ channel: "sms", source: "manual", opted_out_at: new Date().toISOString().slice(0, 19).replace("T", " ") });
			await desk.save_and_close();
			const local = typed.replace(/\D/g, "");
			const mine = await api.list("Mailing Opt Out", { filters: { channel: "sms", address: ["in", [phone, local]] }, fields: ["name", "address", "source", "channel"] });
			expect(mine, "один запис відмови").toHaveLength(1);
			expect(mine[0]).toMatchObject({ source: "manual", channel: "sms" });
			// BUG CRM-02-2: номер зберігається як 050…, а не нормалізований +380… — docs/тестування/дефекти/CRM-02-2.md
			expect.soft(mine[0].address, "BUG CRM-02-2: номер нормалізований до +380…").toBe(phone);
		});

		await test.step("повторна відмова того самого номера не створює дубль: ключ — канал і адреса", async () => {
			await expect(api.insert({ doctype: "Mailing Opt Out", channel: "sms", address: typed, source: "manual", opted_out_at: "2026-11-20 10:00:00" })).rejects.toThrow();
			expect(await api.list("Mailing Opt Out", { filters: { channel: "sms", address: ["in", [phone, typed.replace(/\D/g, "")]] } })).toHaveLength(1);
		});

		let mailing;
		await test.step("розсилка-чернетка: канал SMS, ручна аудиторія з двох лідів (один відписаний), текст", async () => {
			await O.ensure_stages(admin);
			const recipients = [];
			for (const [i, address] of [[1, `+38067${digits.slice(0, 7)}`], [2, phone]]) {
				const source = await api.insert({ doctype: "Lead Source", title: `Дж ${i} ${tag}`, code: `R${i}${tag.slice(-5)}` });
				const lead = await api.insert({ doctype: "Lead", lead_name: `Адресат ${i} ${tag}`, is_company: 0, source: source.name, stage: "Новий", responsible: owner.name, main_phone: address });
				recipients.push({ recipient_doctype: "Lead", recipient: lead.name, address, recipient_state: "queued" });
			}
			mailing = await api.insert({
				doctype: "Campaign Mailing", title: `Акція ${tag}`, posting_date: "2026-11-20", posting_time: "10:00:00", channel: "sms", channel_setting: channel.name, organization: r.organization, responsible: owner.name, state: "draft",
				audience_kind: "manual", body_text: "Знижка 10 % до кінця тижня", sender_name: "HiveFirm", recipients,
			});
			expect(mailing).toMatchObject({ state: "draft", audience_kind: "manual", channel: "sms" });
			expect(mailing.recipients, "два адресати в ТЧ").toHaveLength(2);
			expect(mailing.total_count, "всього адресатів").toBe(2);
		});

		await test.step("формування адресатів (А1): відписаний номер — «Пропущено», лічильники", async () => {
			await desk.open_form("Campaign Mailing", mailing.name);
			const commands = await page.evaluate(() => Object.keys(cur_frm.custom_buttons || {}));
			expect.soft(commands.some((c) => /Сформувати/.test(c)) && commands.some((c) => /Надіслати/.test(c)), "BUG CRM-02-1: на формі розсилки є команди «Сформувати» і «Надіслати»").toBe(true);
			const saved = await api.get_doc("Campaign Mailing", mailing.name);
			expect.soft(saved.recipients.filter((x) => x.recipient_state === "skipped").map((x) => x.address), "BUG CRM-02-1: відписаний номер має стан «Пропущено»").toEqual([phone]);
			expect.soft(saved.skipped_count, "BUG CRM-02-1: лічильник пропущених").toBe(1);
		});
	});
});

test("VYR-01 Виробництво: специфікація, замовлення на виробництво, складання, собівартість", async ({ page, desk, api, admin, tag }) => {
	// BUG VYR-01-1: «Виробництво» не рахує собівартість: суми документа й продукції 0, продукція надходить на склад за 0 (А5) — docs/тестування/дефекти/VYR-01-1.md
	// BUG VYR-01-2: після виробництва замовлення не отримує «Випущено» і стан «Виконано» (А3) — docs/тестування/дефекти/VYR-01-2.md
	// BUG VYR-01-3: звіт «Собівартість виробництва» не будує рядків — docs/тестування/дефекти/VYR-01-3.md
	test.fail(true, "BUG VYR-01-1");
	test.fail(true, "BUG VYR-01-2");
	test.fail(true, "BUG VYR-01-3");
	await O.with_options(admin, { use_production: 1 }, async () => {
		const r = await refs(api);
		const settings = await api.get_doc("HiveFirm Settings", "HiveFirm Settings");
		const sale = { r, business_line: settings.default_business_line };
		const product = await make_item(api, `${tag}P`);
		const m1 = await make_item(api, `${tag}A`);
		const m2 = await make_item(api, `${tag}B`);
		// матеріали на складі: 100 × 40 і 100 × 10
		await S.make_stock(api, sale, 100, 40, m1);
		await S.make_stock(api, sale, 100, 10, m2);
		const uom = { uom: r.uom, conversion_factor: 1 };

		let bom;
		await test.step("специфікація виробу: 2 од. матеріалу A і 1 од. матеріалу B на 1 виріб; стан «Діє»", async () => {
			bom = await api.insert({
				doctype: "Bill of Materials", title: `Специфікація ${tag}`, item: product.name, qty: 1, ...uom, state: "active", valid_from: "2026-01-01",
				materials: [{ item: m1.name, qty_kind: "per_unit", qty: 2, ...uom }, { item: m2.name, qty_kind: "per_unit", qty: 1, ...uom }],
			});
			expect(bom).toMatchObject({ state: "active", item: product.name, qty: 1 });
			expect(bom.materials.map((x) => [x.item, x.qty, x.qty_kind])).toEqual([[m1.name, 2, "per_unit"], [m2.name, 1, "per_unit"]]);
		});

		const warehouse = r.warehouse;
		let order;
		await test.step("замовлення на виробництво 5 виробів: потреба матеріалів за специфікацією 10 + 5; проведення пише регістр замовлень", async () => {
			order = await api.submit({
				doctype: "Production Order", posting_date: "2026-11-20", posting_time: "10:00:00", organization: r.organization, state: "planned", department: r.department, warehouse_output: warehouse, warehouse_materials: warehouse,
				start_date: "2026-11-20", finish_date: "2026-11-30", business_line: settings.default_business_line,
				products: [{ item: product.name, bom: bom.name, qty: 5, uom_doctype: "UOM", ...uom }],
				materials: [{ product_row: 1, item: m1.name, qty: 10, uom_doctype: "UOM", ...uom }, { product_row: 1, item: m2.name, qty: 5, uom_doctype: "UOM", ...uom }],
			});
			expect(order.docstatus).toBe(1);
			expect(await S.movements(api, "Production Orders Register", { registrar: order.name }), "Прихід 5 виробів у регістр замовлень на виробництво").toMatchObject([{ production_order: order.name, item: product.name, qty: 5, direction: "receipt" }]);
		});

		let production;
		await test.step("складання за замовленням: матеріали списано зі складу, випуск 5, собівартість = 10 × 40 + 5 × 10 = 450 (А5)", async () => {
			production = await api.submit({
				doctype: "Production", posting_date: "2026-11-20", posting_time: "11:00:00", operation_kind: "assembly", organization: r.organization, production_order: order.name, department: r.department,
				source_warehouse: warehouse, target_warehouse: warehouse, business_line: settings.default_business_line, labour_source: "norms",
				products: [{ item: product.name, bom: bom.name, qty: 5, uom_doctype: "UOM", ...uom, cost_share: 100 }],
				materials: [{ product_row: 1, item: m1.name, qty: 10, uom_doctype: "UOM", ...uom }, { product_row: 1, item: m2.name, qty: 5, uom_doctype: "UOM", ...uom }],
			});
			const stock = await S.movements(api, "Stock", { registrar: production.name });
			const by = (item) => stock.find((x) => x.item === item);
			expect(by(m1.name), "списання матеріалу A: 10 × 40").toMatchObject({ qty: -10, amount: -400, direction: "expense" });
			expect(by(m2.name), "списання матеріалу B: 5 × 10").toMatchObject({ qty: -5, amount: -50, direction: "expense" });
			expect(by(product.name), "випуск: Прихід 5 виробів на склад").toMatchObject({ qty: 5, direction: "receipt" });
			expect.soft(by(product.name).amount, "BUG VYR-01-1: продукція надходить за собівартістю 450").toBe(450);
			const doc = await api.get_doc("Production", production.name);
			expect.soft([doc.materials_cost, doc.labour_cost, doc.total_cost], "BUG VYR-01-1: materials_cost, labour_cost, total_cost").toEqual([450, 0, 450]);
			expect.soft(doc.products[0].amount, "BUG VYR-01-1: сума рядка продукції = total_cost × 100 %").toBe(450);
			expect(await S.movements(api, "Production Orders Register", { registrar: production.name }), "випуск закриває замовлення на 5").toMatchObject([{ production_order: order.name, qty: -5, direction: "expense" }]);
			expect(sum(await S.movements(api, "Work In Progress", { registrar: production.name })), "незавершене виробництво: матеріали 450").toBe(450);
		});

		await test.step("замовлення на виробництво після випуску: «Випущено» 5, стан «Виконано» (А3)", async () => {
			const after = await api.get_doc("Production Order", order.name);
			expect.soft(after.products[0].produced_qty, "BUG VYR-01-2: випущено 5").toBe(5);
			expect.soft(after.state, "BUG VYR-01-2: стан «Виконано»").toBe("completed");
		});

		await test.step("залишки: матеріали A 90, B 95, виріб 5", async () => {
			expect(await S.balance(api, "Stock", { item: m1.name, warehouse })).toBe(90);
			expect(await S.balance(api, "Stock", { item: m2.name, warehouse })).toBe(95);
			expect(await S.balance(api, "Stock", { item: product.name, warehouse })).toBe(5);
		});

		await test.step("звіт «Собівартість виробництва»: затрати 450, випуск 5, собівартість одиниці 90", async () => {
			await desk.open();
			const rows = await desk.report("Production Cost Report", { date_from: "2026-11-01", date_to: "2026-11-30", organization: r.organization, production_order: order.name });
			const mine = rows.find((x) => x.production_order === order.name && x.item === product.name) || {};
			expect.soft(mine, "BUG VYR-01-3: рядок звіту: затрати 450, випуск 5, собівартість одиниці 90").toMatchObject({ costs: 450, produced: 5, unit_cost: 90 });
		});
	});
});

test("ROB-01 Роботи: замовлення-наряд, облік часу, відрядний наряд, завантаження ресурсів", async ({ page, desk, api, admin, tag }) => {
	test.fail(true, "BUG ROB-01-1");
	const Z = require("../lib/zar");
	await O.with_options(admin, { use_work_orders: 1, use_time_tracking: 1, use_piecework: 1 }, async () => {
		const r = await refs(api);
		const staff = await Z.make_staff(api, tag, { salary: 0 });
		const e = staff.employee.name;
		const kind = await admin.insert({ doctype: "Resource Kind", title: `Майстер ${tag}`, resource_type: "employee" });
		const resource = await admin.insert({ doctype: "Enterprise Resource", title: `Майстер ${tag}`, resource_kind: kind.name, employee: e, department: r.department, work_schedule: staff.schedule.name, capacity: 1, cost_per_hour: 150, is_active: 1 });
		const work_kind = await admin.insert({ doctype: "Work Kind", title: `Ремонт ${tag}`, is_billable: 1 });
		const service = await make_item(api, `${tag}S`, { item_type: "service" });
		const uom = { uom: r.uom, conversion_factor: 1 };
		const rate = (await api.get_doc("VAT Rate", r.vat_rate)).rate;
		const day = "2026-11-16"; // Monday of the past week (the work date may not be later than tomorrow)

		let work_order;
		await test.step("замовлення-наряд: роботи 1 × 600, виконавець — ресурс на 4 години; проведення пише завантаження ресурсу", async () => {
			const { counterparty, contract } = await (async () => {
				const D = require("../lib/data");
				const cp = await D.make_counterparty(api, tag);
				return { counterparty: cp, contract: await D.make_contract(api, cp.name, r.organization) };
			})();
			const vat = Math.round(600 * rate) / 100;
			// стан для замовлень-нарядів (прапорець «Для замовлень-нарядів»): серед стандартних станів такого немає
			const state = await admin.insert({ doctype: "Customer Order State", title: `Наряд ${tag}`, state_group: "open", color: "#9e9e9e", sort_order: 15, for_work_orders: 1 });
			work_order = await api.submit({
				doctype: "Customer Order", operation_kind: "work_order", counterparty: counterparty.name, contract: contract.name, organization: r.organization, department: r.department, order_state: state.name,
				currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable", work_start: `${day} 09:00:00`, work_end: `${day} 13:00:00`,
				works: [{ item: service.name, qty: 1, uom_doctype: "UOM", ...uom, price: 600, amount: 600, vat_rate: r.vat_rate, vat_amount: vat, total: 600 + vat, duration_hours: 4 }],
				performers: [{ employee: e, enterprise_resource: resource.name, line_start: `${day} 09:00:00`, line_end: `${day} 13:00:00`, hours: 4 }],
			});
			expect(work_order.docstatus).toBe(1);
			const load = await S.movements(api, "Resource Load Register", { registrar: work_order.name });
			expect(load, "завантаження ресурсів: один Прихід на виконавця").toHaveLength(1);
			expect(load[0]).toMatchObject({ enterprise_resource: resource.name, load_kind: "work_order", hours: 4, direction: "receipt", customer_order: work_order.name });
			expect(await S.movements(api, "Stock", { registrar: work_order.name }), "наряд без матеріалів запасів не пише").toEqual([]);
		});

		await test.step("облік робочого часу: 4 години за нарядом; регістр «Відпрацьований час» (погодинний)", async () => {
			const entry = await api.submit({
				doctype: "Time Sheet Entry", posting_date: day, posting_time: "18:00:00", organization: r.organization, employee: e, department: staff.department.name,
				entries: [{ work_date: day, work_kind: work_kind.name, customer_order: work_order.name, hours: 4, is_billable: 1, description: "Виконання наряду" }],
			});
			expect((await api.get_doc("Time Sheet Entry", entry.name)).total_hours, "всього годин").toBe(4);
			const worked = await S.movements(api, "Worked Time Register", { registrar: entry.name });
			expect(worked, "один Прихід відпрацьованого часу").toHaveLength(1);
			expect(worked[0]).toMatchObject({ employee: e, record_kind: "hourly", hours: 4, direction: "receipt", work_kind: work_kind.name, order: work_order.name, is_billable: 1 });
		});

		await test.step("відрядний наряд: 10 × 5 = 50; регістр «Відпрацьований час» (відрядний), години 0", async () => {
			const piece = await api.submit({
				doctype: "Piecework Order", posting_date: day, posting_time: "18:30:00", organization: r.organization, department: staff.department.name, state: "done", order: work_order.name,
				works: [{ employee: e, item: service.name, qty: 10, uom: r.uom, conversion_factor: 1, rate: 5, amount: 50 }],
			});
			expect((await api.get_doc("Piecework Order", piece.name)).total_amount, "всього за нарядом").toBe(50);
			const worked = await S.movements(api, "Worked Time Register", { registrar: piece.name });
			expect(worked).toHaveLength(1);
			expect(worked[0]).toMatchObject({ employee: e, record_kind: "piecework", piece_qty: 10, piece_amount: 50, hours: 0, direction: "receipt", item: service.name });
		});

		await test.step("звіт «Завантаження ресурсів» за тиждень 16–22.11: фонд 40, заплановано 4, фактично 4, вільно 36, завантаження 10 %", async () => {
			await desk.open();
			const rows = await desk.report("Resource Load Report", { date_from: day, date_to: "2026-11-22", organization: r.organization, enterprise_resource: resource.name });
			// BUG ROB-01-1: звіт «Завантаження ресурсів» не будує рядків — docs/роботи-і-послуги/звіт-завантаження-ресурсів.md, docs/тестування/дефекти/ROB-01-1.md
			const mine = rows.find((x) => x.enterprise_resource === resource.name) || {};
			expect.soft(mine, "BUG ROB-01-1: ресурс: фонд часу 40, заплановано 4, фактично 4, вільно 36, завантаження 10 %").toMatchObject({ capacity_hours: 40, planned_hours: 4, actual_hours: 4, free_hours: 36, load_percent: 10 });
		});
	});
});

test("BUD-01 Бюджетування: бюджет, план-факт грошей і доходів", async ({ page, desk, api, admin, tag }) => {
	// BUG BUD-01-1: звіт «План-факт грошових коштів» не будує рядків (каркас) — docs/тестування/дефекти/BUD-01-1.md
	test.fail(true, "BUG BUD-01-1");
	test.fail(true, "BUG BUD-01-4");
	test.fail(true, "BUG BUD-01-2");
	test.fail(true, "BUG BUD-01-3");
	await O.with_options(admin, { use_budgeting: 1 }, async () => {
		const r = await refs(api);
		const settings = await api.get_doc("HiveFirm Settings", "HiveFirm Settings");
		// предвизначений сценарій «Базовий» створюється при першому вмиканні бюджетування (сценарії-планування.md); власний сценарій — місячний
		const scenario = await api.insert({ doctype: "Planning Scenario", code: `S${tag.slice(-6)}`, title: `Сценарій ${tag}`, periodicity: "month", is_active: 1 });
		const income = await admin.insert({ doctype: "Income Expense Item", code: `I${tag.slice(-7)}`, title: `Дохід ${tag}`, is_group: 0, item_kind: "income", management_account: "60" });
		const expense = await admin.insert({ doctype: "Income Expense Item", code: `E${tag.slice(-7)}`, title: `Витрата ${tag}`, is_group: 0, item_kind: "expense", expense_class: "direct", expense_element: "Інші операційні витрати", management_account: "70" });
		const receipt = await admin.insert({ doctype: "Cash Flow Item", code: `R${tag.slice(-7)}`, title: `Надходження ${tag}`, is_group: 0, direction: "receipt", cash_flow_activity: "operating" });
		const payment = await admin.insert({ doctype: "Cash Flow Item", code: `P${tag.slice(-7)}`, title: `Платіж ${tag}`, is_group: 0, direction: "payment", cash_flow_activity: "operating" });
		const head = { posting_date: "2026-11-20", posting_time: "12:00:00", organization: r.organization, scenario: scenario.name, period_from: "2026-11-01", period_to: "2026-11-30" };
		const common = { department: r.department, business_line: settings.default_business_line };

		let pnl;
		await test.step("бюджет доходів і витрат на листопад 2026: дохід 10 000, витрата 6 000; проведення пише регістр бюджетів", async () => {
			pnl = await api.insert({
				doctype: "Budget", ...head, budget_kind: "income_expense", state: "draft",
				lines: [{ period: "2026-11-01", ...common, income_expense_item: income.name, amount: 10000 }, { period: "2026-11-01", ...common, income_expense_item: expense.name, amount: 6000 }],
			});
			expect(await S.movements(api, "Budget Register", { registrar: pnl.name }), "до проведення регістр порожній").toEqual([]);
			await api.call("frappe.client.submit", { doc: pnl });
			const posted = await api.get_doc("Budget", pnl.name);
			expect(posted.docstatus).toBe(1);
			expect(posted.state, "проведений бюджет — «Затверджений»").toBe("approved");
			const rows = await S.movements(api, "Budget Register", { registrar: pnl.name });
			const by = (item) => rows.find((x) => x.item === item);
			expect(rows, "один Прихід на рядок").toHaveLength(2);
			expect(by(income.name), "дохід: напрям «Дохід», період, виміри рядка").toMatchObject({ direction: "income", amount: 10000, plan_period: "2026-11-01", budget_kind: "income_expense", scenario: scenario.name, department: r.department, business_line: settings.default_business_line, item_type: "Income Expense Item" });
			expect(by(expense.name), "витрата: напрям «Витрата»").toMatchObject({ direction: "expense", amount: 6000 });
		});

		await test.step("другий проведений бюджет на ті ж виміри (період, сценарій, стаття) не проводиться", async () => {
			const duplicate = await api.insert({ doctype: "Budget", ...head, budget_kind: "income_expense", state: "draft", lines: [{ period: "2026-11-01", ...common, income_expense_item: income.name, amount: 1 }] });
			await expect(api.call("frappe.client.submit", { doc: duplicate })).rejects.toThrow(/вже є в бюджеті/);
		});

		await test.step("рядок із періодом не за кроком сценарію (15.11 при місячному кроці) не записується", async () => {
			// BUG BUD-01-2: бюджет з періодом рядка не за кроком сценарію записується без помилки (А1) — docs/тестування/дефекти/BUD-01-2.md
			const outcome = await api.insert({ doctype: "Budget", ...head, budget_kind: "income_expense", state: "draft", lines: [{ period: "2026-11-15", ...common, income_expense_item: income.name, amount: 1 }] }).then(
				(doc) => ({ saved: doc.name }),
				(e) => ({ error: e.message })
			);
			expect.soft(outcome.error, "BUG BUD-01-2: період 15.11 при місячному кроці відхилено повідомленням «Період … не відповідає …»").toMatch(/не відповідає/);
			if (outcome.saved) await admin.delete("Budget", outcome.saved);
		});

		await test.step("бюджет руху грошових коштів: надходження 8 000, платіж 5 000", async () => {
			const cash = await api.insert({
				doctype: "Budget", ...head, budget_kind: "cash_flow", state: "draft",
				lines: [{ period: "2026-11-01", ...common, cash_flow_item: receipt.name, amount: 8000 }, { period: "2026-11-01", ...common, cash_flow_item: payment.name, amount: 5000 }],
			});
			await api.call("frappe.client.submit", { doc: cash });
			const rows = await S.movements(api, "Budget Register", { registrar: cash.name });
			expect(rows.map((x) => [x.item, x.direction, x.amount]).sort()).toEqual([[payment.name, "payment", 5000], [receipt.name, "receipt", 8000]].sort());
			const total = await api.get_doc("Budget", cash.name);
			// BUG BUD-01-3: підсумки бюджету (total_in, total_out, total_net) ніде не рахуються — docs/тестування/дефекти/BUD-01-3.md
			expect.soft([total.total_in, total.total_out, total.total_net], "BUG BUD-01-3: підсумки: надходження, платежі, чисте").toEqual([8000, 5000, 3000]);
		});

		await test.step("звіт «План-факт доходів і витрат»: план 10 000 / 6 000, факт 0, відхилення", async () => {
			await desk.open();
			// BUG BUD-01-4: звіт «План-факт доходів і витрат» не відкривається: ModuleNotFoundError «budget_vs_actual_p&l» — docs/тестування/дефекти/BUD-01-4.md
			const rows = await desk.report("Budget vs Actual P&L", { period_from: "2026-11-01", period_to: "2026-11-30", organization: r.organization, scenario: scenario.name });
			const row = (item) => rows.find((x) => x.income_expense_item === item || x.item === item) || {};
			expect.soft(row(income.name), "BUG BUD-01-4: дохід: план 10 000, факт 0, відхилення −10 000 (actual − plan)").toMatchObject({ plan: 10000, actual: 0, deviation: -10000 });
			expect.soft(row(expense.name), "BUG BUD-01-4: витрата: план 6 000, факт 0, відхилення 6 000 (plan − actual)").toMatchObject({ plan: 6000, actual: 0, deviation: 6000 });
		});

		await test.step("звіт «План-факт грошових коштів»: план надходжень 8 000 і платежів 5 000", async () => {
			const rows = await desk.report("Budget vs Actual Cash", { period_from: "2026-11-01", period_to: "2026-11-30", organization: r.organization, scenario: scenario.name });
			const row = (item) => rows.find((x) => x.cash_flow_item === item || x.item === item) || {};
			expect.soft(row(receipt.name), "BUG BUD-01-1: надходження: план 8 000").toMatchObject({ plan: 8000 });
			expect.soft(row(payment.name), "BUG BUD-01-1: платежі: план 5 000").toMatchObject({ plan: 5000 });
		});
	});
});
