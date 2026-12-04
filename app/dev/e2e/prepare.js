// Підготовка сайту до e2e-сценаріїв (ідемпотентно, можна запускати перед кожним прогоном):
// завершує майстер налаштування і перший запуск BeeOne («Вирішити пізніше»), створює тестового користувача і мінімальні довідники:
// валюта UAH, організація, склад, підрозділ, каса, банк і банківський рахунок, облікова політика.
// Записи шукаються за назвою «… E2E» і створюються лише коли їх нема.
// Запуск: dev/e2e/run.sh prepare (адміністратор і адреса сайту — з лізнутого пул-стеку).
const { Api } = require("./lib/api");
const { DATA } = require("./lib/data");

const BASE = process.env.E2E_URL;
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD;
const USER = process.env.E2E_USER;
const PASSWORD = process.env.E2E_PASSWORD;

// ролі, що знімають контролі продукту (від'ємний залишок, кредитний ліміт): сценарії перевіряють контролі
const SKIP_ROLES = ["Administrator", "Guest", "All", "Desk User", "Negative Stock Poster", "Credit Limit Override"];

function edrpou(seed) {
	const base = String(seed).padStart(7, "0");
	let w = seed >= 3000000 && seed < 6000000 ? [7, 1, 2, 3, 4, 5, 6] : [1, 2, 3, 4, 5, 6, 7];
	let check = [...base].reduce((s, d, i) => s + +d * w[i], 0) % 11;
	if (check === 10) check = [...base].reduce((s, d, i) => s + +d * (w[i] + 2), 0) % 11;
	return base + (check < 10 ? check : 0);
}

function iban(mfo, account) {
	const bban = `${mfo}${String(account).padStart(19, "0")}`;
	const check = 98n - (BigInt(bban + "301000") % 97n);
	return `UA${String(check).padStart(2, "0")}${bban}`;
}

async function step(label, fn) {
	const r = await fn();
	console.log(`✓ ${label}${r ? ": " + r : ""}`);
	return r;
}

(async () => {
	const admin = await new Api(BASE).login("Administrator", ADMIN_PASSWORD);

	await step("валюта UAH", async () => {
		const uah = await admin.get_doc("Currency", "UAH");
		const fix = { enabled: 1, title: uah.title || "Гривня", numeric_code: uah.numeric_code || "980", fraction_digits: 2,
			words_main_forms: uah.words_main_forms || "гривня, гривні, гривень", words_main_gender: uah.words_main_gender || "feminine",
			words_fraction_forms: uah.words_fraction_forms || "копійка, копійки, копійок", words_fraction_gender: uah.words_fraction_gender || "feminine" };
		if (Object.entries(fix).some(([k, v]) => uah[k] !== v)) await admin.update("Currency", "UAH", fix);
		return "UAH";
	});

	const org = await step("організація", async () => {
		const doc = await admin.ensure({ title: DATA.organization }, {
			doctype: "Organization", title: DATA.organization, full_name: `Товариство з обмеженою відповідальністю «${DATA.organization}»`,
			legal_entity_kind: "legal_entity", edrpou: edrpou(4729113), legal_address: "м. Київ, вул. Тестова, 1",
		});
		return doc.name;
	});

	// Константи обліку: заповнюються лише порожні (сайт після модульних тестів може не мати визначених елементів);
	// валюта обліку — UAH, бо її ставить і майстер налаштування.
	await step("налаштування обліку", async () => {
		const s = await admin.get_doc("HiveFirm Settings", "HiveFirm Settings");
		const valid = async (doctype, name) => name && (await admin.exists(doctype, { name }));
		const state = async (doctype) =>
			(await admin.list(doctype, { filters: { state_group: "open", deletion_mark: 0 }, order_by: "sort_order asc, name asc", limit: 1 }))[0]?.name ||
			(await admin.insert({ doctype, title: "Новий E2E", state_group: "open" })).name;
		const flow = async (id, title, direction) =>
			(await admin.ensure({ predefined_id: id }, { doctype: "Cash Flow Item", title, is_group: 0, direction, cash_flow_activity: "operating", predefined_id: id })).name;
		const links = {
			default_organization: ["Organization", async () => org],
			default_vat_rate: ["VAT Rate", async () => (await admin.ensure({ rate: 20, vat_kind: "taxable", disabled: 0 }, { doctype: "VAT Rate", vat_name: "20%", vat_kind: "taxable", rate: 20 })).name],
			new_customer_order_state: ["Customer Order State", () => state("Customer Order State")],
			new_supplier_order_state: ["Supplier Order State", () => state("Supplier Order State")],
			cash_flow_item_customer_receipts: ["Cash Flow Item", () => flow("customer_receipts", "Надходження від покупців", "receipt")],
			cash_flow_item_supplier_payments: ["Cash Flow Item", () => flow("supplier_payments", "Оплата постачальникам", "payment")],
			default_business_line: ["Business Line", async () => (await admin.ensure({ deletion_mark: 0 }, { doctype: "Business Line", title: "Основна діяльність", is_overhead: 0 })).name],
		};
		const fix = {};
		if (s.accounting_currency !== "UAH") fix.accounting_currency = "UAH";
		if (!s.accounting_start_date) fix.accounting_start_date = "2026-01-01";
		for (const [field, [doctype, make]] of Object.entries(links)) if (!(await valid(doctype, s[field]))) fix[field] = await make();
		if (Object.keys(fix).length) await admin.update("HiveFirm Settings", "HiveFirm Settings", fix);
		return Object.keys(fix).length ? "змінено: " + Object.keys(fix).join(", ") : "без змін";
	});

	await step("майстер налаштування", async () => {
		// на завершеному сайті метод нічого не змінює
		await admin.call("frappe.desk.page.setup_wizard.setup_wizard.setup_complete", {
			args: { language: "Українська", country: "Ukraine", timezone: "Europe/Kyiv", currency: "UAH", full_name: "Тестувальник E2E", email: USER, password: PASSWORD },
		});
	});

	// перший запуск BeeOne на свіжому сайті питає «Як ви хочете почати?» поверх робочого столу: «Вирішити пізніше»
	await step("перший запуск BeeOne", async () => ((await admin.call("frappe.beeone.setup.choose", { choice: "later" })).already ? "вже вирішено" : "відкладено"));

	await step(`користувач ${USER}`, async () => {
		const roles = (await admin.list("Role", { filters: { disabled: 0, desk_access: 1 }, fields: ["name"] }))
			.map((r) => r.name)
			.filter((r) => !SKIP_ROLES.includes(r));
		const fields = { first_name: "Тестувальник", last_name: "E2E", enabled: 1, user_type: "System User", language: "uk", send_welcome_email: 0 };
		if (!(await admin.exists("User", { name: USER }))) await admin.insert({ doctype: "User", email: USER, ...fields });
		await admin.update("User", USER, { ...fields, new_password: PASSWORD, roles: roles.map((role) => ({ role })) });
		return `${roles.length} ролей`;
	});

	await step("склад", async () => (await admin.ensure({ title: DATA.warehouse }, { doctype: "Business Unit", title: DATA.warehouse, unit_type: "warehouse" })).name);

	await step("підрозділ", async () => {
		const name = (await admin.ensure({ title: DATA.department }, { doctype: "Business Unit", title: DATA.department, unit_type: "department" })).name;
		// the constant «Основний підрозділ» fills «Підрозділ» of a new document (docs/продажі/замовлення-покупця.md:333)
		const s = await admin.get_doc("HiveFirm Settings", "HiveFirm Settings");
		if (!s.default_department || !(await admin.exists("Business Unit", { name: s.default_department }))) await admin.update("HiveFirm Settings", "HiveFirm Settings", { default_department: name });
		return name;
	});

	await step("каса", async () => (await admin.ensure({ title: DATA.cash_box }, { doctype: "Cash Box", title: DATA.cash_box, organization: org, currency: "UAH" })).name);

	await step("банківський рахунок", async () => {
		await admin.ensure({ name: DATA.bank_mfo }, { doctype: "Bank", mfo: DATA.bank_mfo, title: "Тестовий банк E2E", is_manual: 1, is_active: 1 });
		const code = iban(DATA.bank_mfo, 26007000000000001n);
		return (await admin.ensure({ iban: code }, { doctype: "Bank Account", owner_type: "organization", owner: org, iban: code, bank: DATA.bank_mfo, currency: "UAH", title: DATA.bank_account })).name;
	});

	await step("облікова політика", async () =>
		(await admin.ensure({ organization: org }, { doctype: "Accounting Policy", organization: org, valid_from: "2026-01-01", tax_system: "general", cost_method: "average_month" })).name);

	console.log("сайт готовий");
})().catch((e) => {
	console.error("✗ " + e.message);
	process.exit(1);
});
