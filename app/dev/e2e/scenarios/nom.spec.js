// Розділ 3 «Номенклатура і ціни» docs/тестування/сценарії-e2e.md, номенклатура (NOM-01…NOM-06).
// Очікування — з docs/номенклатура (номенклатура.md, одиниці-виміру.md, характеристики.md, партії.md, серійні-номери.md,
// штрихкоди.md, набори.md) і docs/продажі/видаткова-накладна.md, не з поведінки програми. Дані — через API з унікальним tag;
// дія, яку перевіряє сценарій, — у браузері там, де її робить користувач у формі.
const { test, expect } = require("../lib/fixtures");
const { refs, make_item, today } = require("../lib/data");
const S = require("../lib/sales");

const soft = expect.configure({ soft: true });

// the error a call must give: its text (the server message), or an empty string when the call succeeded
async function error_of(call) {
	try {
		await call();
		return "";
	} catch (e) {
		return e.message;
	}
}

// the check digit of an EAN-13 from its 12 digits
function ean13(base) {
	const sum = [...base].reduce((s, d, i) => s + +d * (i % 2 ? 3 : 1), 0);
	return base + ((10 - (sum % 10)) % 10);
}

// a unique valid EAN-13 of the run
function new_ean13() {
	return ean13(`482${String(Date.now()).slice(-7)}${Math.floor(Math.random() * 90 + 10)}`);
}

// the button «Записати» of the item form (Ctrl+S does not reach the form while the focus is in a drop-down list);
// when the form is not saved, the messages of the server are the failure
async function save_item(desk, page) {
	await desk.active().locator('.page-head [aria-label="Записати"]').filter({ visible: true }).first().click();
	await desk.idle();
	const saved = () => page.evaluate(() => !cur_frm.is_new() && !cur_frm.is_dirty());
	if (!(await saved())) expect(await S.messages(page), "форма не записалася: повідомлення сервера").toEqual([]);
	await expect.poll(saved, { message: "форму записано" }).toBe(true);
}

// the settings of the site a scenario changes, put back at the end (as Administrator)
async function with_settings(admin, values, body) {
	const old = await S.set_settings(admin, values);
	try {
		return await body();
	} finally {
		await admin.update("HiveFirm Settings", "HiveFirm Settings", old);
	}
}

// Оприбуткування запасів of an item in its base unit: `qty` on DATA.warehouse
async function receive(api, sale, item, qty, price = 40, values = {}) {
	const { r } = sale;
	const income_item = await api.exists("Income Expense Item", { title: "Лишки при інвентаризації" });
	return api.submit({
		doctype: "Stock Surplus", organization: r.organization, warehouse: r.warehouse, department: r.department, income_item, business_line: sale.business_line,
		inventory: [{ item: item.name, qty, uom_doctype: "UOM", uom: item.stock_uom, price, amount: S.r2(qty * price), ...values }],
	});
}

// a posted Sales Shipment of the sale with these rows (the row of an item of its own: values over S.line)
function shipment_doc(sale, rows) {
	const { r } = sale;
	const head = { organization: r.organization, counterparty: sale.counterparty.name, contract: sale.contract.name, department: r.department, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, vat_taxation: "taxable" };
	const doc = { doctype: "Sales Shipment", ...head, warehouse: sale.r.warehouse, business_line: sale.business_line };
	doc.inventory = rows.map((x) => ({ ...S.line(sale, x.qty, x.price), item: x.item.name, uom: x.item.stock_uom, conversion_factor: 1, ...(x.values || {}) }));
	return doc;
}

test("NOM-01 Новий товар: базова одиниця, ставка ПДВ, група, артикул", async ({ page, desk, api, admin, tag }) => {
	// BUG NOM-01-1: форма нової номенклатури не підставляє ставку ПДВ за замовчуванням і повне найменування — docs/тестування/дефекти/NOM-01-1.md
	test.fail(true, "BUG NOM-01-1");
	const r = await refs(api);
	const settings = await api.get_doc("HiveFirm Settings", "HiveFirm Settings");
	const sku = `АРТ-${tag.slice(-8)}`;
	const group = await api.insert({ doctype: "Item", item_name: `Група ${tag}`, is_group: 1 });
	const uom = await api.get_doc("UOM", "кілограм");

	// ставка ПДВ номенклатури видима за ввімкненого «Обліку ПДВ» (docs/номенклатура/номенклатура.md:192)
	await with_settings(admin, { use_vat_accounting: 1 }, async () => {
		await desk.open();
		await desk.new_doc("Item");
		let name;
		await test.step("нова форма: тип «Запас», ставка ПДВ за замовчуванням з констант", async () => {
			// doc:154 тип при створенні — «Запас»; doc:188 ставка — «Ставка ПДВ за замовчуванням»
			expect(await desk.value("item_type"), "тип нового елемента").toBe("stock");
			soft(await desk.value("vat_rate"), "ставка ПДВ за замовчуванням").toBe(settings.default_vat_rate);
		});
		await test.step("шапка: найменування, артикул, базова одиниця, група", async () => {
			await desk.fill("item_name", `Товар ${tag}`);
			// doc:128 повне найменування = найменування після його введення
			soft(await desk.value("full_name"), "повне найменування в формі").toBe(`Товар ${tag}`);
			await desk.show_field("sku");
			await desk.fill("sku", sku);
			await desk.show_field("stock_uom");
			await desk.fill_link("stock_uom", uom.name);
			await desk.show_field("vat_rate");
			await expect(desk.field("vat_rate"), "ставка ПДВ видима за ввімкненого «Обліку ПДВ»").toBeVisible();
			// ставку, яку форма не підставила, користувач вибирає сам
			if (!(await desk.value("vat_rate"))) await desk.fill_link("vat_rate", (await api.get_doc("VAT Rate", settings.default_vat_rate)).vat_name);
			await desk.show_field("parent_item");
			await desk.fill_link("parent_item", group.item_name);
			await save_item(desk, page);
			name = await desk.value("name");
		});
		await test.step("записаний елемент: код, повне найменування, одиниця, ставка, група, артикул", async () => {
			const item = await api.get_doc("Item", name);
			// doc:27 код — 11 цифр, присвоюється автоматично; doc:128/136 повне найменування = найменування
			expect(item.item_code, "код").toMatch(/^\d{11}$/);
			expect(item.item_name).toBe(`Товар ${tag}`);
			expect(item.full_name, "повне найменування").toBe(`Товар ${tag}`);
			expect(item.sku, "артикул").toBe(sku);
			expect(item.stock_uom, "базова одиниця").toBe(uom.name);
			expect(item.vat_rate, "ставка ПДВ").toBe(settings.default_vat_rate);
			expect(item.parent_item, "група").toBe(group.name);
			expect(item.item_type).toBe("stock");
			expect(item.replenishment_method, "спосіб поповнення «Закупівля» (doc:159)").toBe("purchase");
			expect(await desk.value("item_code"), "код у формі").toBe(item.item_code);
		});
	});

	await test.step("перевірки запису: обов'язкові поля, елемент не може мати батьком не групу", async () => {
		const base = { doctype: "Item", item_name: `Перевірка ${tag}`, item_type: "stock", stock_uom: uom.name, vat_rate: r.vat_rate };
		// doc:396 «Не заповнено поле „{поле}“»
		expect(await error_of(() => api.insert({ ...base, stock_uom: undefined })), "без одиниці").toContain("Не заповнено поле „Одиниця виміру“");
		expect(await error_of(() => api.insert({ ...base, vat_rate: undefined })), "без ставки ПДВ").toContain("Не заповнено поле „Ставка ПДВ“");
		expect(await error_of(() => api.insert({ ...base, item_name: undefined })), "без найменування").toContain("Не заповнено поле „Найменування“");
		const plain = await make_item(api, `${tag}-П`);
		expect(await error_of(() => api.insert({ ...base, parent_item: plain.name })), "батько — не група").toContain("не є групою");
	});
});

test("NOM-02 Послуга: тип «Послуга» не веде залишків", async ({ page, desk, api, admin, tag }) => {
	// BUG NOM-02-1: форма послуги показує поля запасу й лишає спосіб поповнення «Закупівля» — docs/тестування/дефекти/NOM-02-1.md
	test.fail(true, "BUG NOM-02-1");
	const r = await refs(api);
	let name;
	await with_settings(admin, { use_vat_accounting: 1 }, async () => {
		await desk.open();
		await desk.new_doc("Item");
		await test.step("форма: тип «Послуга» — поля запасу сховано, з'являється код ДКПП", async () => {
			await desk.fill("item_name", `Послуга ${tag}`);
			await desk.select("item_type", "Послуга");
			await desk.idle();
			await desk.show_field("stock_uom");
			if (!(await desk.value("stock_uom"))) await desk.fill_link("stock_uom", "кілограм");
			// doc:90 «Послуга»: service_code замість customs_code; без партій, способу поповнення, способу списання, специфікації
			await expect(desk.field("service_code"), "код ДКПП видимий для послуги").toBeVisible();
			for (const f of ["replenishment_method", "write_off_method", "use_batches", "default_bom"]) {
				await expect.soft(desk.field(f), `поле «${f}» не показується для послуги`).toBeHidden();
			}
			soft(await desk.value("replenishment_method") || null, "спосіб поповнення послуги порожній").toBeNull();
			await desk.show_field("service_code");
			await expect(desk.input("service_code"), "поле коду ДКПП").toBeVisible();
			await desk.fill("service_code", "62.01.11");
			// ставку ПДВ, яку форма не підставила (BUG NOM-01), користувач вибирає сам
			await desk.show_field("vat_rate");
			if (!(await desk.value("vat_rate"))) await desk.fill_link("vat_rate", (await api.get_doc("VAT Rate", r.vat_rate)).vat_name);
			await save_item(desk, page);
			name = await desk.value("name");
		});
	});
	const service = await api.get_doc("Item", name);
	expect(service.item_type).toBe("service");
	expect(service.service_code).toBe("62.01.11");
	soft(service.replenishment_method || null, "послуга без способу поповнення (doc:218)").toBeNull();
	expect(service.use_batches, "послуга без партій").toBe(0);

	await test.step("перевірки сервера: партії й серійні номери недоступні послузі; код ДКПП за форматом", async () => {
		const base = { doctype: "Item", item_name: `Послуга-2 ${tag}`, item_type: "service", stock_uom: service.stock_uom, vat_rate: r.vat_rate };
		// doc:400, 308: облік за партіями / серійними номерами — лише для «Запас»
		expect(await error_of(() => api.insert({ ...base, use_batches: 1 })), "партії для послуги").toBeTruthy();
		expect(await error_of(() => api.insert({ ...base, use_serial_numbers: 1 })), "серійні номери для послуги").toBeTruthy();
		// doc:209 «Код ДКПП має формат NN.NN.NN»
		expect(await error_of(() => api.insert({ ...base, service_code: "ABC" })), "код ДКПП").toContain("Код ДКПП має формат NN.NN.NN");
	});

	await test.step("продаж послуги: акт без руху складу; у видаткову накладну послугу не можна", async () => {
		const sale = await S.make_sale(api, tag, { item_type: "service" });
		// doc:324 видаткова накладна — лише запаси і набори: «Номенклатура „{н}“ (рядок {n}) не є запасом»
		const refused = await error_of(() => api.submit(shipment_doc(sale, [{ item: sale.item, qty: 1, price: 100 }])));
		expect(refused, "послуга у видатковій накладній").toMatch(/не є запасом/);
		const order = await S.make_order(api, sale, [{ qty: 2, price: 500 }]);
		const act = await api.call("hivefirm.sales.doctype.customer_order.customer_order_basis.make_service_act", { source_name: order.name });
		act.business_line = act.business_line || sale.business_line;
		const posted = await api.submit(act);
		// docs/продажі/акт-виконаних-робіт.md:296-316: регістр «Запаси» не рухається, борг покупця є
		expect(await S.movements(api, "Stock", { registrar: posted.name }), "рух складу").toEqual([]);
		expect(await S.movements(api, "Stock", { item: sale.item.name }), "залишок послуги").toEqual([]);
		expect(await S.debt(api, sale), "борг за акт").toBe(1200);
	});
});

test("NOM-03 Одиниці виміру товару: пакування з коефіцієнтом, у документах лише одиниці цього товару", async ({ page, desk, api, tag }) => {
	// BUG NOM-03-1: вибір одиниці в рядку документа: помилка сервера «немає права доступу до поля UOM.item», список одиниць порожній — docs/тестування/дефекти/NOM-03-1.md
	test.fail(true, "BUG NOM-03-1");
	// BUG NOM-03-2: коефіцієнт використаної одиниці змінюється — docs/тестування/дефекти/NOM-03-2.md
	test.fail(true, "BUG NOM-03-2");
	const r = await refs(api);
	const sale = await S.make_sale(api, tag, { item: { stock_uom: "кілограм" } });
	const other = await make_item(api, `${tag}-Інший`, { stock_uom: "кілограм" });
	let pack;
	await test.step("пакування «упаковка» = 12 кг: найменування за правилом, коефіцієнт", async () => {
		pack = await api.insert({ doctype: "Item UOM", item: sale.item.name, uom: "упаковка", conversion_factor: 12 });
		// docs/номенклатура/одиниці-виміру.md:75 «{скорочення одиниці} ({коефіцієнт} {скорочення базової одиниці})»
		expect(pack.uom_name, "найменування упаковки").toBe("упаковка (12 кг)");
		expect(pack.conversion_factor).toBe(12);
		expect(pack.uom_code, "код").toMatch(/^\d+$/);
	});
	await test.step("перевірки: базова одиниця, повтор, коефіцієнт, одиниця іншого товару", async () => {
		const add = (values) => api.insert({ doctype: "Item UOM", item: sale.item.name, ...values });
		// doc:105 «Одиниця „{о}“ є базовою для номенклатури „{н}“»; «Одиниця „{о}“ уже є в номенклатури „{н}“»; «Коефіцієнт має бути більшим за нуль»
		expect(await error_of(() => add({ uom: "кілограм", conversion_factor: 1 })), "базова одиниця як упаковка").toContain("є базовою");
		expect(await error_of(() => add({ uom: "упаковка", conversion_factor: 20 })), "та сама одиниця вдруге").toContain("уже є");
		expect(await error_of(() => add({ uom: "тонна", conversion_factor: 0 })), "коефіцієнт 0").toContain("Коефіцієнт має бути більшим за нуль");
	});
	await test.step("документ: у рядку вибирається одиниця лише цього товару", async () => {
		await receive(api, sale, sale.item, 30);
		const draft = await api.insert(shipment_doc(sale, [{ item: sale.item, qty: 1, price: 100, values: { uom: "кілограм", conversion_factor: 1 } }]));
		await desk.open();
		await desk.open_form("Sales Shipment", draft.name);
		await desk.select_tab("Товари, послуги").catch(() => {});
		await desk.cell("inventory", 1, "uom").click();
		const input = desk.cell("inventory", 1, "uom").locator("input").filter({ visible: true }).first();
		await input.fill("");
		await page.waitForTimeout(800);
		const options = await page.locator("[role=listbox] [role=option], .awesomplete li").filter({ visible: true }).allInnerTexts();
		// doc одиниці-виміру.md:8: базова одиниця товару й пакування цього товару; чужі пакування й довільні одиниці не показуються
		soft(options.join(" | "), "варіанти одиниці").toMatch(/кілограм/);
		soft(options.join(" | "), "варіанти одиниці").toMatch(/упаковка/);
		soft(options.join(" | "), "лише одиниці цього товару (немає «тонна»)").not.toMatch(/тонна/);
		await page.keyboard.press("Escape");
	});
	await test.step("проведення: 2 упаковки = 24 кг (коефіцієнт рядка), рух складу в базових одиницях", async () => {
		const doc = shipment_doc(sale, [{ item: sale.item, qty: 2, price: 100, values: { uom_doctype: "Item UOM", uom: pack.name, conversion_factor: 12 } }]);
		const posted = await api.submit(doc);
		expect(posted.docstatus).toBe(1);
		expect((await S.stock(api, sale)).total, "залишок: 30 − 2 × 12").toBe(6);
		expect(await S.balance(api, "Stock", { registrar: posted.name }), "видаток у базових одиницях").toBe(-24);
	});
	await test.step("одиниця чужого товару в документі відхиляється", async () => {
		const foreign_pack = await api.insert({ doctype: "Item UOM", item: other.name, uom: "упаковка", conversion_factor: 6 });
		const refused = await error_of(() => api.insert(shipment_doc(sale, [{ item: sale.item, qty: 1, price: 100, values: { uom_doctype: "Item UOM", uom: foreign_pack.name, conversion_factor: 6 } }])));
		// doc одиниці-виміру.md:8: колонка `uom` — базова одиниця номенклатури рядка або її елемент довідника
		soft(refused, "упаковка іншого товару в рядку").toBeTruthy();
	});
	await test.step("використана одиниця не змінюється", async () => {
		// doc одиниці-виміру.md:111 «Коефіцієнт не можна змінити: одиниця використовується в {n} документах»
		soft(await error_of(() => api.update("Item UOM", pack.name, { conversion_factor: 10 })), "коефіцієнт використаної одиниці").toContain("не можна змінити");
	});
});

test("NOM-04 Характеристики, партії, серійні номери: вибір у документах, контроль заповнення", async ({ page, desk, api, admin, tag }) => {
	// BUG NOM-04-1: прострочена партія продається при block_expired_batch_sale = так — docs/тестування/дефекти/NOM-04-1.md
	test.fail(true, "BUG NOM-04-1");
	await with_settings(admin, { use_item_variants: 1, use_batches: 1, use_serial_numbers: 1, block_expired_batch_sale: 1 }, async () => {
		const sale = await S.make_sale(api, tag, { item: { use_variants: 1, use_batches: 1 }, contract: {} });
		const plain = await make_item(api, `${tag}-Проста`);
		await test.step("характеристика: належить номенклатурі, документ без неї не проводиться", async () => {
			const variant = await api.insert({ doctype: "Item Variant", item: sale.item.name, variant_name: `Червоний ${tag}` });
			const foreign_item = await make_item(api, `${tag}-Чужа`, { use_variants: 1 });
			const foreign = await api.insert({ doctype: "Item Variant", item: foreign_item.name, variant_name: `Чужий ${tag}` });
			sale.variant = variant;
			// doc характеристики.md / номенклатура.md:288: use_variants робить item_variant обов'язковою в рядках документів
			const without = await error_of(() => api.submit(shipment_doc(sale, [{ item: sale.item, qty: 1, price: 100 }])));
			expect(without, "без характеристики").toContain("Не заповнено колонку „Характеристика“");
			const wrong = await error_of(() => api.insert(shipment_doc(sale, [{ item: sale.item, qty: 1, price: 100, values: { item_variant: foreign.name } }])));
			expect(wrong, "характеристика іншого товару").toContain("не належить номенклатурі");
		});
		await test.step("партія: лише для номенклатури з обліком партій; прострочена партія не продається", async () => {
			// doc партії.md:54 «Для номенклатури „{н}“ облік за партіями не ведеться»
			expect(await error_of(() => api.insert({ doctype: "Item Batch", item: plain.name, batch_no: `П-${tag}` })), "партія для товару без обліку партій").toContain("облік за партіями не ведеться");
			const fresh = await api.insert({ doctype: "Item Batch", item: sale.item.name, batch_no: `Свіжа-${tag}`, expiry_date: "2099-12-31" });
			const old = await api.insert({ doctype: "Item Batch", item: sale.item.name, batch_no: `Стара-${tag}`, expiry_date: "2020-01-01" });
			await receive(api, sale, sale.item, 5, 40, { item_variant: sale.variant.name, batch: fresh.name });
			await receive(api, sale, sale.item, 5, 40, { item_variant: sale.variant.name, batch: old.name });
			expect(await error_of(() => api.insert({ doctype: "Item Batch", item: sale.item.name, batch_no: `Свіжа-${tag}` })), "дубль номера партії").toContain("уже є партія");
			const expired = await error_of(() => api.submit(shipment_doc(sale, [{ item: sale.item, qty: 1, price: 100, values: { item_variant: sale.variant.name, batch: old.name } }])));
			// doc партії.md:81 block_expired_batch_sale = так → продаж простроченої партії заборонено
			soft(expired, "прострочена партія").toMatch(/Термін придатності/);
			sale.fresh = fresh;
		});
		await test.step("відвантаження з характеристикою й партією: рух складу несе обидві", async () => {
			const posted = await api.submit(shipment_doc(sale, [{ item: sale.item, qty: 2, price: 100, values: { item_variant: sale.variant.name, batch: sale.fresh.name } }]));
			const moves = await S.movements(api, "Stock", { registrar: posted.name });
			expect(moves.map((m) => [m.item_variant, m.batch, m.qty])).toEqual([[sale.variant.name, sale.fresh.name, -2]]);
		});
		await test.step("серійні номери: лише для запасу з увімкненим обліком; номер унікальний", async () => {
			const serial_item = await make_item(api, `${tag}-Сер`, { use_serial_numbers: 1 });
			const sn = await api.insert({ doctype: "Serial Number", item: serial_item.name, serial_number: `SN-${tag}-1` });
			expect(sn.item).toBe(serial_item.name);
			expect(await error_of(() => api.insert({ doctype: "Serial Number", item: serial_item.name, serial_number: `SN-${tag}-1` })), "дубль серійного номера").toBeTruthy();
			expect(await error_of(() => api.insert({ doctype: "Serial Number", item: plain.name, serial_number: `SN-${tag}-2` })), "серійний номер для товару без обліку").toBeTruthy();
			// doc номенклатура.md:308: вмикати можна лише для запасу
			expect(await error_of(() => api.insert({ doctype: "Item", item_name: `Послуга-С ${tag}`, item_type: "service", stock_uom: "кілограм", vat_rate: sale.r.vat_rate, use_serial_numbers: 1 })), "серійний облік послуги").toBeTruthy();
			// видаткова накладна: номер, якого немає на складі, не відвантажується (docs/номенклатура/серійні-номери.md:143)
			const issue = shipment_doc({ ...sale, item: serial_item }, [{ item: serial_item, qty: 1, price: 100 }]);
			issue.serial_numbers = [{ inventory_row: 1, serial_number: sn.name }];
			expect(await error_of(() => api.submit(issue)), "серійний номер без залишку").toMatch(/відсутній на складі|недоступний/);
		});
	});
});

test("NOM-05 Штрихкоди: пошук товару в документі за штрихкодом", async ({ page, desk, api, tag }) => {
	// BUG NOM-05-1: тип штрихкоду не визначається автоматично — docs/тестування/дефекти/NOM-05-1.md
	test.fail(true, "BUG NOM-05-1");
	// BUG NOM-05-2: швидкий пошук номенклатури за штрихкодом нічого не знаходить — docs/тестування/дефекти/NOM-05-2.md
	test.fail(true, "BUG NOM-05-2");
	const sale = await S.make_sale(api, tag, { item: { stock_uom: "кілограм" } });
	const other = await make_item(api, `${tag}-Інший`);
	const pack = await api.insert({ doctype: "Item UOM", item: sale.item.name, uom: "упаковка", conversion_factor: 12 });
	const code = new_ean13();
	const pack_code = new_ean13();
	await test.step("штрихкоди товару: основний і упаковки, тип визначається автоматично", async () => {
		const one = await api.insert({ doctype: "Item Barcode", barcode: code, item: sale.item.name, uom: "кілограм" });
		const pack_barcode = await api.insert({ doctype: "Item Barcode", barcode: pack_code, item: sale.item.name, uom: "упаковка" });
		// docs/номенклатура/штрихкоди.md:36 тип штрихкоду визначається автоматично: 13 цифр з контрольною — EAN-13
		soft(one.barcode_type, "тип штрихкоду EAN-13").toBe("ean13");
		soft(pack_barcode.barcode_type, "тип штрихкоду упаковки").toBe("ean13");
		// штрихкод унікальний у всьому регістрі
		expect(await error_of(() => api.insert({ doctype: "Item Barcode", barcode: code, item: other.name, uom: "кілограм" })), "дубль штрихкоду").toBeTruthy();
	});
	const params = { caller_doctype: "Sales Shipment", warehouse: sale.r.warehouse, date: today() };
	const scan = (barcode) => api.call("hivefirm.inventory.page.item_picker.item_picker.scan", { params: JSON.stringify(params), barcode });
	await test.step("сканер у документі: штрихкод → номенклатура й одиниця; невідомий штрихкод — сигнал", async () => {
		const found = await scan(code);
		expect(found.beep, "штрихкод знайдено").toBeFalsy();
		expect([found.selected.item, found.selected.uom], "номенклатура й одиниця за штрихкодом").toEqual([sale.item.name, "кілограм"]);
		const packed = await scan(pack_code);
		expect([packed.selected.item, packed.selected.uom], "упаковка за штрихкодом упаковки").toEqual([sale.item.name, "упаковка"]);
		const unknown = await scan(new_ean13());
		expect(unknown.beep, "невідомий штрихкод").toBe(true);
	});
	await test.step("швидкий пошук номенклатури за штрихкодом у полі вибору документа", async () => {
		// docs/номенклатура/номенклатура.md:29 пошук — за кодом, найменуванням, артикулом і штрихкодом
		const found = await api.call("frappe.desk.search.search_link", { doctype: "Item", txt: code, filters: JSON.stringify({ is_group: 0 }) });
		soft(found.map((x) => x.value), "результат пошуку за штрихкодом").toContain(sale.item.name);
	});
	await test.step("відвантаження за знайденою позицією: проведення з упаковкою зі штрихкоду", async () => {
		await receive(api, sale, sale.item, 30);
		const picked = (await scan(pack_code)).selected;
		const posted = await api.submit(shipment_doc(sale, [{ item: sale.item, qty: 1, price: 100, values: { uom_doctype: "Item UOM", uom: pack.name, conversion_factor: 12 } }]));
		expect(await S.balance(api, "Stock", { registrar: posted.name })).toBe(-12);
	});
});

test("NOM-06 Набори: набір у продажу списує складові", async ({ page, desk, api, admin, tag }) => {
	// BUG NOM-06-1: тип «Набір» дозволений при вимкненій опції «Набори» — docs/тестування/дефекти/NOM-06-1.md
	test.fail(true, "BUG NOM-06-1");
	// BUG NOM-06-2: склад набору записується при сумі часток вартості не 100 % — docs/тестування/дефекти/NOM-06-2.md
	test.fail(true, "BUG NOM-06-2");
	// BUG NOM-06-3: проведення накладної з набором не списує складові — docs/тестування/дефекти/NOM-06-3.md
	test.fail(true, "BUG NOM-06-3");
	const r = await refs(api);
	// тип «Набір» недоступний, поки вимкнено опцію «Набори» (doc номенклатура.md:160)
	const off = await error_of(() => api.insert({ doctype: "Item", item_name: `Набір-0 ${tag}`, item_type: "bundle", stock_uom: "кілограм", vat_rate: r.vat_rate }));
	soft(off, "набір без опції «Набори»").toContain("недоступний");
	await with_settings(admin, { use_bundles: 1 }, async () => {
		const sale = await S.make_sale(api, tag, { item: { item_type: "bundle", item_name: `Набір ${tag}` } });
		const a = await make_item(api, `${tag}-А`, { stock_uom: "кілограм" });
		const b = await make_item(api, `${tag}-Б`, { stock_uom: "кілограм" });
		await api.insert({ doctype: "Item UOM", item: b.name, uom: "упаковка", conversion_factor: 5 });
		await test.step("склад набору: А ×3 (25 %) і 1 упаковка Б = 5 кг (75 %)", async () => {
			const bundle = await api.insert({
				doctype: "Item Bundle", bundle_item: sale.item.name,
				components: [
					{ component: a.name, qty: 3, uom: "кілограм", conversion_factor: 1, cost_share: 25 },
					{ component: b.name, qty: 1, uom: "упаковка", conversion_factor: 5, cost_share: 75 },
				],
			});
			expect(bundle.components.length).toBe(2);
			// doc набори.md:146: Σ часток вартості = 100
			const bundle2 = await make_item(api, `${tag}-Н2`, { item_type: "bundle", stock_uom: "кілограм" });
			const shares = await error_of(() => api.insert({ doctype: "Item Bundle", bundle_item: bundle2.name, components: [{ component: a.name, qty: 1, uom: "кілограм", conversion_factor: 1, cost_share: 40 }, { component: b.name, qty: 1, uom: "кілограм", conversion_factor: 1, cost_share: 40 }] }));
			soft(shares, "Σ часток вартості ≠ 100 — склад не записується").toContain("Сума часток вартості має дорівнювати 100 %");
		});
		await test.step("залишки складових, набір власних залишків не має", async () => {
			await receive(api, sale, a, 20);
			await receive(api, sale, b, 30);
			expect((await S.stock(api, sale, a)).total).toBe(20);
			expect((await S.stock(api, sale, sale.item)).total, "власний залишок набору").toBe(0);
		});
		await test.step("продаж 2 наборів по 200: рухи складу по складових (а не по набору)", async () => {
			const posted = await api.submit(shipment_doc(sale, [{ item: sale.item, qty: 2, price: 200 }]));
			const moves = await S.movements(api, "Stock", { registrar: posted.name });
			const by_item = (id) => moves.filter((m) => m.item === id).reduce((s, m) => s + m.qty, 0);
			// doc набори.md:14: qty рядка × conversion_factor рядка × (qty компонента × conversion_factor компонента)
			const moved = moves.map((m) => [m.item === sale.item.name ? "набір" : m.item === a.name ? "А" : m.item === b.name ? "Б" : m.item, m.qty]);
			soft(by_item(a.name), `А: 2 × 3 (рухи складу: ${JSON.stringify(moved)})`).toBe(-6);
			soft(by_item(b.name), "Б: 2 × (1 × 5)").toBe(-10);
			soft(by_item(sale.item.name), "по самому набору руху немає").toBe(0);
			soft((await S.stock(api, sale, a)).total, "залишок А").toBe(14);
			soft((await S.stock(api, sale, b)).total, "залишок Б").toBe(20);
			// регістр продажів отримує суму набору, розподілену за частками вартості (400: А 100, Б 300)
			const sales = await S.movements(api, "Sales Register", { sales_document: posted.name });
			const amount = (id) => sales.filter((m) => m.item === id).reduce((s, m) => s + m.amount, 0);
			soft([amount(a.name), amount(b.name)], "сума набору за частками 25/75").toEqual([100, 300]);
		});
		await test.step("набір не купується: у прибуткову накладну його не можна", async () => {
			const supplier = await require("../lib/data").make_supplier(api, tag);
			const refused = await error_of(() => require("../lib/data").post_purchase_receipt(api, tag, supplier, [{ item: sale.item.name, qty: 1, price: 100 }]));
			soft(refused, "набір у закупівлі").toBeTruthy();
		});
	});
});
