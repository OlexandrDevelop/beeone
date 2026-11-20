// Helpers of the sections 10 «Фінанси і бухоблік» and 12 «Майно» (scenarios/fin.spec.js, buh.spec.js, may.spec.js):
//   data      — an isolated organization with a ledger policy, a trade cycle (receipt → sale → payment → other expenses);
//   registers — management and regulated ledger entries of a document, sums by account;
//   periods   — month and quarter bounds of «today» (the month closing locks a period, so a scenario closes its own organization).
// Added to the framework (lib/) only: nothing of the existing helpers is changed.
const { DATA, refs, make_item, make_counterparty, make_contract, make_supplier, make_organization, post_purchase_receipt, post_sales_shipment, today, round2 } = require("./data");
const M = require("./money");

// the period of the scenarios: the previous month — a complete one, so that the month closing may run all its steps (the depreciation
// step is made for the end of the month, docs/фінанси/закриття-місяця.md, А5) and its closing blocks only the own organization of the
// scenario. from, to — first and last day; day — the date of the documents (the 10th); quarter_end — the end of its quarter (Ф1, Ф2)
function period() {
	const t = today();
	const y = Number(t.slice(0, 4));
	const m = Number(t.slice(5, 7));
	const py = m === 1 ? y - 1 : y;
	const pm = m === 1 ? 12 : m - 1;
	const ym = `${py}-${String(pm).padStart(2, "0")}`;
	const last = (yy, mm) => new Date(Date.UTC(yy, mm, 0)).getUTCDate();
	const q_month = Math.ceil(pm / 3) * 3;
	return { from: `${ym}-01`, to: `${ym}-${last(py, pm)}`, day: `${ym}-10`, quarter_end: `${py}-${String(q_month).padStart(2, "0")}-${last(py, q_month)}`, today: t };
}

// the month before the period of the scenarios (the assets are accepted there, the depreciation is made for the period): first day, 10th day
function earlier() {
	const p = period();
	const y = Number(p.from.slice(0, 4));
	const m = Number(p.from.slice(5, 7));
	const ey = m === 1 ? y - 1 : y;
	const em = m === 1 ? 12 : m - 1;
	const ym = `${ey}-${String(em).padStart(2, "0")}`;
	return { from: `${ym}-01`, day: `${ym}-10` };
}

// an organization of the test (own policy, so its month closing locks nothing of the other scenarios) that keeps the regulated
// ledger from the first day of the period (no earlier month to close first)
async function make_ledger_org(admin, tag, { ledger = true, cost_method = "average_month", since } = {}) {
	const org = await make_organization(admin, tag, cost_method);
	if (ledger) await admin.insert({ doctype: "Ledger Policy", organization: org.name, period: since || period().from, ledger_enabled: 1, statement_form: "small", result_closing_period: "month" });
	return org;
}

// the lines of the regulated ledger written by a document: [{ rule, dr, cr, amount }]
async function ledger_entries(api, registrar) {
	const rows = await api.list("Ledger Entry", { filters: { registrar }, fields: ["rule_code", "account_dr", "account_cr", "amount", "is_manual"], order_by: "creation asc, line_no asc" });
	return rows.map((x) => ({ rule: x.rule_code, dr: x.account_dr, cr: x.account_cr, amount: x.amount }));
}

// the management ledger lines of a document: [{ dr, cr, amount }]
async function management_entries(api, registrar) {
	const rows = await api.list("Management Entry", { filters: { registrar }, fields: ["debit_account", "credit_account", "amount"], order_by: "creation asc" });
	return rows.map((x) => ({ dr: x.debit_account, cr: x.credit_account, amount: x.amount }));
}

// turnover of the management ledger of an organization by account: { "20.1": { dr, cr } }
async function management_turnover(api, organization, filters = {}) {
	const rows = await api.list("Management Entry", { filters: { organization, ...filters }, fields: ["debit_account", "credit_account", "amount"] });
	const out = {};
	for (const x of rows) {
		if (x.debit_account) (out[x.debit_account] ||= { dr: 0, cr: 0 }).dr = round2(out[x.debit_account].dr + x.amount);
		if (x.credit_account) (out[x.credit_account] ||= { dr: 0, cr: 0 }).cr = round2(out[x.credit_account].cr + x.amount);
	}
	return out;
}

// Dr − Cr of an account by the management turnover
const management_balance = (turnover, account) => round2((turnover[account]?.dr || 0) - (turnover[account]?.cr || 0));

// sum of a field of the rows of a register
async function register_total(api, register, filters, field) {
	const rows = await api.list(register, { filters, fields: [field] });
	return round2(rows.reduce((s, x) => s + (Number(x[field]) || 0), 0));
}

// the test data of a trade: an organization with its supplier, item, cash box (funded) and the documents of the cycle through the API.
// receipt 10 × 10, sale 4 × 30 (before the second receipt), receipt 10 × 20: the average cost of the month is 15, so the closing
// corrects the cost of the sale from 40 to 60; payment to the supplier from the cash box; other expenses 100 (item «Оренда»,
// the overhead line)
async function make_trade(api, admin, tag, { org, other_expenses = 100, post_expenses = true } = {}) {
	org = org || (await make_ledger_org(admin, tag));
	const r = await refs(api);
	const m = { ...(await M.money_refs(api)), organization: org.name };
	const supplier = await make_supplier(api, tag);
	const contract = await make_contract(api, supplier.counterparty.name, org.name, { contract_kind: "with_supplier" });
	const sup = { counterparty: supplier.counterparty, contract };
	const item = await make_item(api, tag);
	const box = await M.make_cash_box(admin, tag, { organization: org.name });
	const p = period();
	const values = { organization: org.name, contract: contract.name, posting_date: p.day, supplier_date: p.day };
	const out = { org, r, m, sup, item, box };
	out.fund = await fund_by_advance(api, m, tag, box, 1000, p.day);
	out.receipt = await post_purchase_receipt(api, `${tag}-1`, sup, [{ item: item.name, qty: 10, price: 10 }], values);
	out.sale = await post_sales_shipment(api, tag, [{ item: item.name, qty: 4, price: 30 }], { organization: org.name, posting_date: p.day });
	out.receipt2 = await post_purchase_receipt(api, `${tag}-2`, sup, [{ item: item.name, qty: 10, price: 20 }], values);
	out.payment = await M.post_cash_payment(api, m, box.name, sup.counterparty, [{ contract: contract.name, amount: 60 }], { posting_date: p.day });
	if (post_expenses) out.expenses = await post_other_expenses(api, tag, out, other_expenses);
	return out;
}

// money to the cash box that is no income: the advance of a customer (a «Інше» receipt would be an income of the period)
async function fund_by_advance(api, m, tag, box, amount, date) {
	const cp = await make_counterparty(api, `${tag}-А`);
	const contract = await make_contract(api, cp.name, m.organization);
	return M.post_cash_receipt(api, m, box.name, cp, [{ contract: contract.name, amount, extra: { settlement_type: "advance" } }], { posting_date: date });
}

// a posted «Інші витрати» of the supplier of the trade: one row, the item «Оренда» (indirect, distributed) on the overhead line; the department
// is the one of the sale: the closing distributes the expense inside a department (docs/фінанси/закриття-місяця.md, А6)
async function post_other_expenses(api, tag, trade, amount, values = {}) {
	return api.submit(await other_expenses_doc(api, tag, trade, amount, values));
}

// the same document, not saved (the scenario posts it in the browser)
async function other_expenses_doc(api, tag, trade, amount, values = {}) {
	const r = trade.r;
	const item = await api.exists("Income Expense Item", { predefined_id: "rent" });
	const overhead = await api.exists("Business Line", { predefined_id: "overhead" });
	return {
		doctype: "Other Expenses", organization: trade.org.name, counterparty: trade.sup.counterparty.name, contract: trade.sup.contract.name, posting_date: period().day,
		currency: "UAH", exchange_rate: 1, exchange_multiplicity: 1, amount_includes_vat: 0, department: r.department,
		expenses: [{ income_expense_item: item, department: r.department, description: `Оренда ${tag}`, business_line: overhead, amount, vat_rate: r.vat_rate, vat_amount: round2(amount * 0.2), total: round2(amount * 1.2) }],
		...values,
	};
}

// the month closing of an organization through the API (the period of the scenarios), as a user posts it
function close_month(api, organization, values = {}) {
	return api.submit({ doctype: "Month Closing", organization, period_month: period().from, lock_after: 0, ...values });
}

// a report through the API (the numbers the browser must show): frappe.desk.query_report.run
async function run_report(api, report_name, filters) {
	return (await api.call("frappe.desk.query_report.run", { report_name, filters })).result;
}

// the text of a failed request of the API (the server message), or null if it succeeded
async function refused(promise) {
	try {
		await promise;
		return null;
	} catch (e) {
		return e.message;
	}
}

module.exports = {
	DATA, period, earlier, make_ledger_org, ledger_entries, management_entries, management_turnover, management_balance, register_total, make_trade, post_other_expenses, other_expenses_doc, close_month,
	run_report, refused,
};
