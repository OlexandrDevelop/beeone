// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-334: Loan form — groups «Договір» (lender, contract, organization, currency) and «Умови» (kind, term,
// principal, rate, dates, ledger account) and the commands «Отримання», «Погашення», «Звіт за кредитом».
const LOAN = "beeone_app.money.doctype.loan.loan";

frappe.ui.form.on("Loan", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Отримання"), () => open_document(frm, "Bank Receipt", "drawdown_defaults"), __("Створити"));
		frm.add_custom_button(__("Погашення"), () => open_document(frm, "Bank Payment", "repayment_defaults"), __("Створити"));
		frm.add_custom_button(__("Звіт за кредитом"), () => open_report(frm));
	},
});

async function open_document(frm, doctype, method) {
	const r = await frappe.call({ method: `${LOAN}.${method}`, args: { loan: frm.doc.name } });
	if (r.message) frappe.new_doc(doctype, r.message);
}

async function open_report(frm) {
	const r = await frappe.call({ method: `${LOAN}.report_route`, args: { loan: frm.doc.name } });
	if (!r.message) return;
	frappe.route_options = r.message.filters;
	frappe.set_route("query-report", r.message.report);
}
