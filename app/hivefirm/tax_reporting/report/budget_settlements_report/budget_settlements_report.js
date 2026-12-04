frappe.query_reports["Budget Settlements Report"] = {
	filters: [
		{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1,
			default: frappe.defaults.get_user_default("Organization") },
		{ fieldname: "date_from", label: __("Period From"), fieldtype: "Date", reqd: 1,
			default: frappe.datetime.year_start() },
		{ fieldname: "date_to", label: __("Period To"), fieldtype: "Date", reqd: 1,
			default: frappe.datetime.get_today() },
		{ fieldname: "tax", label: __("Tax"), fieldtype: "Link", options: "Tax Kind" },
		{ fieldname: "by_period", label: __("By Accrual Periods"), fieldtype: "Check", default: 0 },
	],
	formatter(value, row, column, data, default_formatter) {
		let text = default_formatter(value, row, column, data);
		if (!data || column.fieldtype !== "Currency") return text;
		// an overpayment is shown in brackets, an overdue closing debt in red
		if (flt(value) < 0) {
			text = "(" + format_currency(Math.abs(value), null, 2) + ")";
		}
		if (column.fieldname === "closing" && data.overdue) {
			text = `<span style="color: red">${text}</span>`;
		}
		return text;
	},
};
