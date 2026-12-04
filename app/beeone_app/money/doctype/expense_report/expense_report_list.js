// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Expense Report list (GRO-195): columns date, number, advance holder, spent, balance; filters by period and
// advance holder; newest first; a negative balance (overspend) is red; the state is shown by colour.
frappe.listview_settings["Expense Report"] = {
	add_fields: ["posting_date", "posting_time", "advance_holder", "spent_total", "balance_total", "docstatus", "deletion_mark"],
	order_by: "posting_date desc, posting_time desc, name desc",

	onload(listview) {
		listview.page.add_field({
			fieldname: "period",
			fieldtype: "DateRange",
			label: __("Period"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("posting_date");
				if (value && value[0] && value[1]) {
					listview.filter_area.add([["Expense Report", "posting_date", "between", [value[0], value[1]]]]);
				}
			},
		});
		// the advance holder is a standard filter of the field
	},

	get_indicator(doc) {
		if (doc.deletion_mark) return [__("Позначено на видалення"), "red", "deletion_mark,=,1"];
		if (doc.docstatus === 1) return [__("Проведений"), "green", "docstatus,=,1"];
		if (doc.docstatus === 2) return [__("Скасований"), "red", "docstatus,=,2"];
		return [__("Не проведений"), "gray", "docstatus,=,0"];
	},

	formatters: {
		spent_total(value) {
			return format_currency(value || 0);
		},
		balance_total(value) {
			const text = format_currency(value || 0);
			return flt(value) < 0 ? `<span style="color: var(--red-500)">${text}</span>` : text;
		},
	},
};
