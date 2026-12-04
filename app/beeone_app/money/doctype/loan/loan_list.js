// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-334: Loan list — columns of the description, filters organization, lender, «Лише непогашені»;
// the principal balance is A2 on today, taken from the server.
const LOAN_LIST = "beeone_app.money.doctype.loan.loan";

frappe.listview_settings["Loan"] = {
	add_fields: ["loan_title", "lender", "loan_kind", "term_kind", "principal", "annual_rate", "end_date", "currency", "organization"],
	order_by: "code desc",
	hide_name_column: true,

	onload(listview) {
		listview.page.add_field({
			fieldname: "open_only",
			fieldtype: "Check",
			label: __("Лише непогашені"),
			change() {
				listview.hf_open_only = this.get_value() ? 1 : 0;
				listview.refresh();
			},
		});
	},

	// The balance is filled in by the server for the rows on the page; open-only hides the zero ones.
	refresh(listview) {
		const names = (listview.data || []).map((d) => d.name);
		if (!names.length && !listview.hf_open_only) return;
		frappe.call({
			method: `${LOAN_LIST}.get_list_data`,
			args: { open_only: listview.hf_open_only || 0 },
			callback: (r) => {
				const balances = Object.fromEntries(((r.message || {}).data || []).map((d) => [d.name, d.principal_balance]));
				listview.data = (listview.data || []).filter((d) => !listview.hf_open_only || d.name in balances);
				listview.data.forEach((d) => (d.principal_balance = balances[d.name]));
				listview.render_list && listview.render_list();
			},
		});
	},

	formatters: {
		principal(value, df, doc) {
			return format_currency(value || 0, doc && doc.currency);
		},
		annual_rate(value) {
			return `${flt(value || 0)} %`;
		},
		principal_balance(value, df, doc) {
			return format_currency(value || 0, doc && doc.currency);
		},
	},
};
