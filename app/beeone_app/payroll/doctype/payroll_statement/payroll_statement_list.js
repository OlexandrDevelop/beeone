// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Payroll Statement list (ZAR-086): number, date, month «мм.рррр», payout method, total, paid, state;
// quick filter by state and by month; state indicators. Amounts follow the right «Бачити зарплату» (permlevel).
const PS_LIST = "beeone_app.payroll.doctype.payroll_statement.payroll_statement_list";

const PS_STATES = {
	draft: [__("Чернетка"), "gray"],
	approved: [__("Затверджена"), "blue"],
	partially_paid: [__("Виплачена частково"), "yellow"],
	paid: [__("Виплачена"), "green"],
};

frappe.listview_settings["Payroll Statement"] = {
	add_fields: ["posting_date", "pay_period", "payout_method", "total_amount", "paid_amount", "state"],
	hide_name_column: false,
	order_by: "posting_date desc, creation desc",
	get_indicator(doc) {
		const [label, color] = PS_STATES[doc.state] || PS_STATES.draft;
		return [label, color, `state,=,${doc.state || "draft"}`];
	},
	formatters: {
		pay_period(value) {
			if (!value) return "";
			const [year, month] = String(value).split("-");
			return `${month}.${year}`;
		},
	},
	onload(listview) {
		const state = frappe.meta.get_docfield("Payroll Statement", "state");
		if (state) state.in_standard_filter = 1;

		listview.page.add_field({
			fieldname: "month_filter",
			label: __("Місяць (мм.рррр)"),
			fieldtype: "Data",
			change() {
				const value = (this.get_value() || "").trim();
				listview.filter_area.remove("pay_period");
				if (!value) return;
				if (!/^(0[1-9]|1[0-2])\.\d{4}$/.test(value)) {
					frappe.show_alert({ message: __("Місяць має вигляд мм.рррр"), indicator: "orange" });
					return;
				}
				frappe.call({ method: `${PS_LIST}.month_range`, args: { month: value } }).then((r) => {
					if (r.message) {
						listview.filter_area.add([["Payroll Statement", "pay_period", "between", r.message]]);
					}
				});
			},
		});
	},
};
