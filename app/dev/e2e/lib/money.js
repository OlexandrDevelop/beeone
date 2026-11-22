// Helpers of the sections 7 «Гроші» and 8 «Взаєморозрахунки» (scenarios/gro.spec.js, scenarios/vzr.spec.js):
//   data      — cash boxes, bank accounts and cash/bank documents through the API (preconditions; the action under test is done in the browser);
//   registers — balance of a cash box / account, settlements of a counterparty;
//   reports   — a query report with filters through the browser desk.
// Added to the framework (lib/) only: nothing of the existing helpers is changed.
const { DATA, refs, make_counterparty, make_contract, today, round2 } = require("./data");

// the element of a catalog by its predefined id (Cash Flow Item «customer_receipts», Income Expense Item «other_income» …)
const predefined = (api, doctype, id) => api.exists(doctype, { predefined_id: id });

// the value of a constant of «Налаштування обліку» (HiveFirm Settings); null when the user cannot read it
async function setting(api, field) {
	const s = await api.get_doc("HiveFirm Settings", "HiveFirm Settings").catch(() => null);
	return (s && s[field]) || null;
}

// reference records of the money documents: cash flow items of the receipt/payment, income and expense items, business line.
// The cash flow items are the constants «Стаття надходжень від покупців» / «Стаття виплат постачальникам» — the defaults of the
// operation kinds «Оплата від покупця» / «Оплата постачальнику» (А4, docs/компанія/константи.md); the predefined items when empty.
async function money_refs(api) {
	const r = await refs(api);
	return {
		...r,
		cfi_receipt: (await setting(api, "cash_flow_item_customer_receipts")) || (await predefined(api, "Cash Flow Item", "customer_receipts")),
		cfi_payment: (await setting(api, "cash_flow_item_supplier_payments")) || (await predefined(api, "Cash Flow Item", "supplier_payments")),
		other_income: await predefined(api, "Income Expense Item", "other_income"),
		other_expenses: await predefined(api, "Income Expense Item", "other_expenses"),
		bank_services: await predefined(api, "Income Expense Item", "bank_services"),
		business_line: (await api.list("Business Line", { limit: 1 }))[0]?.name,
		bank_account: await api.exists("Bank Account", { title: DATA.bank_account }),
	};
}

// a cash box of the test: its balance is the test's own, so reports and balances are exact
async function make_cash_box(admin, tag, values = {}) {
	const r = await refs(admin);
	return admin.insert({ doctype: "Cash Box", title: `Каса ${tag}`, organization: r.organization, currency: "UAH", ...values });
}

// IBAN of the Ukrainian bank account: UA + check digits + MFO + 19 digits
function iban(mfo, account) {
	const bban = `${mfo}${String(account).padStart(19, "0")}`;
	const check = 98n - (BigInt(bban + "301000") % 97n);
	return `UA${String(check).padStart(2, "0")}${bban}`;
}

// a bank account of the test organization (or of `organization`) with a unique IBAN
async function make_bank_account(admin, tag, values = {}) {
	const r = await refs(admin);
	const code = iban(DATA.bank_mfo, BigInt(26007000000000000n) + BigInt(Math.floor(Math.random() * 1e9)) * 1000n + BigInt(Math.floor(Math.random() * 1000)));
	return admin.insert({ doctype: "Bank Account", owner_type: "organization", owner: r.organization, iban: code, bank: DATA.bank_mfo, currency: "UAH", title: `Рахунок ${tag}`, ...values });
}

// a row of the payment breakdown: the whole amount to one contract; VAT inside the amount (А5: amount × 20 / 120)
function payment_row(m, contract, amount, values = {}) {
	return { contract, settlement_type: "debt", settlement_amount: amount, payment_amount: amount, vat_rate: m.vat_rate, vat_amount: round2((amount * 20) / 120), ...values };
}

const head = (m, values) => ({ posting_date: today(), organization: m.organization, currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, ...values });

// money from nowhere for a test: «Інше» receipt to the cash box (income item «Інші доходи»)
async function fund_cash(api, m, cash_box, amount) {
	return api.submit({
		doctype: "Cash Receipt", ...head(m, { operation_kind: "other", cash_box, cash_flow_item: m.cfi_receipt, income_expense_item: m.other_income, business_line: m.business_line }),
		document_amount: amount, accepted_from: "Тест E2E",
	});
}

// money to the bank account: a customer's advance (the customer is a new counterparty of the tag)
async function fund_bank(api, m, bank_account, amount, tag) {
	const cp = await make_counterparty(api, `${tag}-Ф`);
	const contract = await make_contract(api, cp.name, m.organization);
	return api.submit({
		doctype: "Bank Receipt", ...head(m, { operation_kind: "customer_payment", bank_account, counterparty: cp.name, cash_flow_item: m.cfi_receipt }),
		document_amount: amount, payment_details: [payment_row(m, contract.name, amount, { settlement_type: "advance" })],
	});
}

// a posted Cash Receipt «Оплата від покупця» of the customer by its contract: rows [{ contract, amount, settlement_document? }]
function post_cash_receipt(api, m, cash_box, customer, rows, values = {}) {
	const total = round2(rows.reduce((s, x) => s + x.amount, 0));
	return api.submit({
		doctype: "Cash Receipt", ...head(m, { operation_kind: "customer_payment", cash_box, counterparty: customer.name, cash_flow_item: m.cfi_receipt }),
		document_amount: total, accepted_from: customer.counterparty_name, payment_details: rows.map((x) => payment_row(m, x.contract, x.amount, x.extra)), ...values,
	});
}

// a posted Cash Payment «Оплата постачальнику»
function post_cash_payment(api, m, cash_box, supplier, rows, values = {}) {
	const total = round2(rows.reduce((s, x) => s + x.amount, 0));
	return api.submit({
		doctype: "Cash Payment", ...head(m, { operation_kind: "supplier_payment", cash_box, counterparty: supplier.name, cash_flow_item: m.cfi_payment }),
		document_amount: total, issued_to: supplier.counterparty_name, payment_details: rows.map((x) => payment_row(m, x.contract, x.amount, x.extra)), ...values,
	});
}

// a posted Bank Receipt «Оплата від покупця»
function post_bank_receipt(api, m, bank_account, customer, rows, values = {}) {
	const total = round2(rows.reduce((s, x) => s + x.amount, 0));
	return api.submit({
		doctype: "Bank Receipt", ...head(m, { operation_kind: "customer_payment", bank_account, counterparty: customer.name, cash_flow_item: m.cfi_receipt }),
		document_amount: total, payment_details: rows.map((x) => payment_row(m, x.contract, x.amount, x.extra)), ...values,
	});
}

// the cash box (or any Link of a form) chosen as a user does: typed and picked from the list of the field; true when the form
// took the value. A form that rejects the pick (the link validation of the field) gets the value in the model, so that the
// scenario goes on past the defect already marked with expect.soft (see the BUG note in the test)
async function pick_link(desk, field, record, text) {
	const picked = await desk.fill_link(field, text).then(() => true, () => false);
	const ok = picked && (await desk.value(field)) === record;
	if (!ok) await desk.model_set({ [field]: record });
	return ok;
}

// the amounts of the payment breakdown and the total of the document put into the form model, as the form has to count them
// (docs/гроші/надходження-в-касу.md, «Підсумки документа», А2, А5); for a scenario that goes on past a form that does not
// (see the BUG note in the test): settlement amount = payment amount, VAT inside the amount, document amount = Σ payment amount
async function count_payment_rows(desk, vat_rate, table = "payment_details") {
	const doc = await desk.doc();
	for (const [i, row] of (doc[table] || []).entries()) {
		const amount = row.payment_amount || 0;
		const values = {};
		if (!row.settlement_amount) values.settlement_amount = amount;
		if (!row.vat_rate && vat_rate) values.vat_rate = vat_rate;
		if (!row.vat_amount) values.vat_amount = round2((amount * 20) / 120);
		if (Object.keys(values).length) await desk.model_set(values, table, i + 1);
	}
	const rows = (await desk.doc())[table] || [];
	await desk.model_set({ document_amount: round2(rows.reduce((s, x) => s + (x.payment_amount || 0), 0)) });
}

// the rows of a table without a value in `field` are removed (Tab out of the last cell adds an empty row), as a user deletes them
async function drop_rows_without(desk, table, field) {
	await desk.page.evaluate(([t, f]) => {
		cur_frm.fields_dict[t].grid.grid_rows.filter((r) => !r.doc[f]).forEach((r) => r.remove());
		cur_frm.refresh_field(t);
	}, [table, field]);
	await desk.idle();
}

// a valid RNOKPP (10 digits with the check digit) from a nine-digit seed
function rnokpp(seed) {
	const base = String(seed).padStart(9, "0");
	const check = [...base].reduce((s, d, i) => s + +d * [-1, 5, 7, 9, 4, 6, 10, 5, 7][i], 0) % 11 % 10;
	return base + check;
}

// an employee (with its individual) of the test organization, who may be an advance holder; `admin` — the Administrator client
async function make_employee(admin, tag, values = {}) {
	const r = await refs(admin);
	const individual = await admin.insert({
		doctype: "Individual", last_name: "Підзвітний", first_name: "Іван", middle_name: "Петрович", birth_date: "1990-01-01", gender: "male",
		tax_id: rnokpp(100000000 + Math.floor(Math.random() * 800000000)),
	});
	return admin.insert({ doctype: "Employee", employee_number: String(Date.now()).slice(-9), individual: individual.name, organization: r.organization, employment_type: "main", payout_method: "cash", ...values });
}

// a cash flow item of the test (the predefined ones of the catalog are not all on a site): direction receipt | payment
function make_cash_flow_item(api, tag, direction, values = {}) {
	return api.insert({ doctype: "Cash Flow Item", title: `Стаття ${direction} ${tag}`, direction, cash_flow_activity: "operating", ...values });
}

// the predefined accounts of the management chart (docs/фінанси/управлінський-план-рахунків.md), as hivefirm/finance/data/management_accounts.py
// makes them: code, title, parent, type (null for a group), quantity, currency, off balance, subconto (null — the settlement document)
const MANAGEMENT_ACCOUNTS = [
	["00", "Допоміжний рахунок", null, "active_passive", 0, 0, 0, []], ["10", "Грошові кошти", null, null, 0, 0, 0, []],
	["10.1", "Каса", "10", "active", 0, 1, 0, ["Cash Box"]], ["10.2", "Банківські рахунки", "10", "active", 0, 1, 0, ["Bank Account"]],
	["10.3", "Гроші в дорозі", "10", "active", 0, 1, 0, ["Acquiring Terminal"]], ["20", "Запаси", null, null, 0, 0, 0, []],
	["20.1", "Запаси на складах", "20", "active", 1, 0, 0, ["Business Unit", "Item", "Item Batch"]], ["30", "Розрахунки з покупцями", null, null, 0, 0, 0, []],
	["30.1", "Борг покупців", "30", "active", 0, 1, 0, ["Counterparty", "Counterparty Contract", null]], ["30.2", "Аванси від покупців", "30", "passive", 0, 1, 0, ["Counterparty", "Counterparty Contract", null]],
	["31", "Розрахунки з постачальниками", null, null, 0, 0, 0, []], ["31.1", "Борг постачальникам", "31", "passive", 0, 1, 0, ["Counterparty", "Counterparty Contract", null]],
	["31.2", "Аванси постачальникам", "31", "active", 0, 1, 0, ["Counterparty", "Counterparty Contract", null]], ["32", "Розрахунки з підзвітними особами", null, "active_passive", 0, 1, 0, ["Employee", null]],
	["33", "Розрахунки з персоналом", null, "passive", 0, 0, 0, ["Employee"]], ["34", "Розрахунки з бюджетом", null, "active_passive", 0, 0, 0, ["Tax Kind"]],
	["36", "Кредити та позики", null, "passive", 0, 1, 0, ["Counterparty", "Counterparty Contract"]], ["40", "Необоротні активи", null, "active", 1, 0, 0, ["Fixed Asset"]],
	["41", "Знос необоротних активів", null, "passive", 0, 0, 0, ["Fixed Asset"]], ["50", "Капітал", null, null, 0, 0, 0, []],
	["50.1", "Власний капітал", "50", "passive", 0, 0, 0, []], ["50.2", "Нерозподілений прибуток", "50", "active_passive", 0, 0, 0, []],
	["60", "Доходи", null, "result", 0, 0, 0, ["Income Expense Item", "Business Line"]], ["70", "Витрати", null, "result", 0, 0, 0, ["Income Expense Item", "Business Line", "Business Unit"]],
	["80", "Фінансовий результат", null, "result", 0, 0, 0, ["Business Line"]], ["90", "Позабалансові", null, null, 0, 0, 1, []],
	["90.1", "Запаси, прийняті на комісію", "90", "active", 1, 0, 1, ["Counterparty", "Item"]], ["90.2", "Списана дебіторська заборгованість", "90", "active", 0, 0, 1, ["Counterparty"]],
];

// the management chart is complete: returns the codes of the accounts that were missing (the site of a fresh install has none, BUG GRO-05-1),
// and creates them as the patch create_management_accounts would, so that the scenario goes on past the defect
async function ensure_management_chart(admin) {
	const have = new Set((await admin.list("Management Account", { fields: ["code"] })).map((x) => x.code));
	const missing = MANAGEMENT_ACCOUNTS.filter((a) => !have.has(a[0])).map((a) => a[0]);
	for (const [code, title, parent, kind, quantity, currency, off, subconto] of MANAGEMENT_ACCOUNTS) {
		if (have.has(code)) continue;
		await admin.insert({
			doctype: "Management Account", code, title, is_group: kind === null ? 1 : 0, parent_account: parent, account_type: kind || "active_passive",
			quantity_accounting: quantity, currency_accounting: currency, off_balance: off, predefined_id: "acc_" + code.replace(".", "_"),
			subconto: subconto.map((reference_doctype) => ({ reference_doctype, is_dynamic: reference_doctype === null ? 1 : 0, turnover_only: 0 })),
		});
	}
	return missing;
}

// the cash limits of the register «Ліміти готівкових розрахунків» (docs/гроші/надходження-в-касу.md, «Початкові дані»): business 10 000, individual 50 000
// from 01.01.2026; returns the types that were missing (a fresh site has none, BUG GRO-07-1) and creates them as the patch seed_cash_limits would
async function ensure_cash_limits(admin) {
	const have = new Set((await admin.list("Cash Limit", { fields: ["counterparty_type"], filters: { period_start: "2026-01-01" } })).map((x) => x.counterparty_type));
	const missing = [];
	for (const [counterparty_type, limit_amount] of [["business", 10000], ["individual", 50000]]) {
		if (have.has(counterparty_type)) continue;
		missing.push(counterparty_type);
		await admin.insert({ doctype: "Cash Limit", period_start: "2026-01-01", counterparty_type, limit_amount });
	}
	return missing;
}

// ---------------------------------------------------------------- bank exchange (GRO-08, GRO-09)

const fs = require("fs");
const path = require("path");

// a valid EDRPOU (8 digits with the check digit) from a 7-digit seed
function edrpou_code(seed) {
	const base = String(seed).padStart(7, "0");
	const w = seed >= 3000000 && seed < 6000000 ? [7, 1, 2, 3, 4, 5, 6] : [1, 2, 3, 4, 5, 6, 7];
	let check = [...base].reduce((s, d, i) => s + +d * w[i], 0) % 11;
	if (check === 10) check = [...base].reduce((s, d, i) => s + +d * (w[i] + 2), 0) % 11;
	return base + (check < 10 ? check : 0);
}

// a new unique EDRPOU of a counterparty (the seeds of the tests do not repeat)
const new_edrpou = () => edrpou_code(6000000 + Math.floor(Math.random() * 3999999));

// the text of a fixture file of dev/e2e/fixtures with the {{NAME}} marks replaced by `vars`
function fixture(file, vars) {
	const text = fs.readFileSync(path.join(__dirname, "..", "fixtures", file), "utf8");
	return text.replace(/\{\{(\w+)\}\}/g, (_, k) => {
		if (!(k in vars)) throw new Error(`fixture ${file}: no value for {{${k}}}`);
		return vars[k];
	});
}

// the statement file attached to the site (a private File), the way the form attaches it: returns the file_url
async function upload_file(api, filename, content) {
	const form = new FormData();
	form.append("file", new Blob([content], { type: "text/plain" }), filename);
	form.append("is_private", "1");
	const res = await fetch(`${api.base}/api/method/upload_file`, { method: "POST", headers: { Cookie: api.cookie, Accept: "application/json" }, body: form });
	const data = await res.json();
	if (!res.ok || !data.message) throw new Error(`upload_file ${filename}: ${res.status} ${JSON.stringify(data).slice(0, 300)}`);
	return data.message.file_url;
}

// the text of a file of the site (an export file of the bank exchange is in Windows-1251, as the 1C client-bank exchange)
async function download_text(api, file_url, encoding = "windows-1251") {
	const res = await fetch(api.base + file_url, { headers: { Cookie: api.cookie } });
	if (!res.ok) throw new Error(`GET ${file_url}: ${res.status}`);
	return new TextDecoder(encoding).decode(await res.arrayBuffer());
}

// the exchange rule of the bank account (Exchange Rule, handler bank_exchange) with the format of the statement
function make_exchange_rule(admin, tag, bank_account, values = {}, options = {}) {
	return admin.insert({
		doctype: "Exchange Rule", rule_name: `Банк ${tag}`, handler: "bank_exchange", direction: "Import", enabled: 1, schedule: "Manual",
		options: JSON.stringify({ bank_account, statement_format: "ibank2", ...options }), ...values,
	});
}

// a Bank Exchange Run of the statement file and its run (the method `run` of the document); returns { run, result }
async function run_exchange(api, m, rule, bank_account, file_url, values = {}) {
	const run = await api.insert({
		doctype: "Bank Exchange Run", mode: "import_statement", organization: m.organization, bank_account, statement_format: "ibank2", exchange_rule: rule,
		statement_file: file_url, matched_only: 1, ...values,
	});
	const result = await api.call("run_doc_method", { docs: JSON.stringify(run), method: "run" });
	return { run, result };
}

// the sum of a register resource over the rows of its filters (an expense is written negative)
async function register_sum(api, register, filters, resource = "amount") {
	const rows = await api.list(register, { filters, fields: [resource] });
	return round2(rows.reduce((s, x) => s + (Number(x[resource]) || 0), 0));
}

// balance of a cash box (kind cash) or a bank account (kind bank) by the register «Грошові кошти» (the names of cash boxes and bank accounts
// come from different counters and coincide: the kind is part of the key)
const cash_balance = (api, account, kind = "cash") => register_sum(api, "Cash Balance", { cash_account: account, cash_kind: kind }, "amount_currency");

// debt/advance of the customer by the register «Розрахунки з покупцями» / of the supplier by «Розрахунки з постачальниками»
const customer_balance = (api, counterparty, settlement_type, contract) =>
	register_sum(api, "Customer Settlements", { counterparty, settlement_type, ...(contract ? { contract } : {}) });
const supplier_balance = (api, counterparty, settlement_type, contract) =>
	register_sum(api, "Supplier Settlements", { counterparty, settlement_type, ...(contract ? { contract } : {}) });

// a day `days` before today (YYYY-MM-DD, Kyiv)
function days_ago(days) {
	const d = new Date(`${today()}T12:00:00Z`);
	d.setUTCDate(d.getUTCDate() - days);
	return d.toISOString().slice(0, 10);
}

module.exports = {
	predefined, money_refs, make_cash_box, make_bank_account, iban, payment_row, fund_cash, fund_bank, post_cash_receipt, post_cash_payment, post_bank_receipt,
	edrpou_code, new_edrpou, fixture, upload_file, download_text, make_exchange_rule, run_exchange, MANAGEMENT_ACCOUNTS, ensure_management_chart, ensure_cash_limits, rnokpp, make_employee, make_cash_flow_item, pick_link, count_payment_rows, drop_rows_without, register_sum, cash_balance, customer_balance, supplier_balance, days_ago,
};
