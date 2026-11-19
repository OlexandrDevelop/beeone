// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Payroll Accrual list (ZAR-075): number, date, month (мм.рррр), department, sums, SSC; quick filter by month;
// indicator «Проведено / Чернетка». Sum columns are hidden by Frappe without the right «Бачити зарплату».
frappe.listview_settings["Payroll Accrual"] = {
	add_fields: ["posting_date", "pay_period", "department", "docstatus"],
	hide_name_column: false,
	order_by: "posting_date desc, posting_time desc, creation desc",
	get_indicator(doc) {
		return doc.docstatus === 1
			? [__("Проведено"), "green", "docstatus,=,1"]
			: [__("Чернетка"), "orange", "docstatus,=,0"];
	},
	formatters: {
		pay_period(value) {
			return value ? moment(value).format("MM.YYYY") : "";
		},
	},
	onload() {
		["pay_period", "organization", "department"].forEach((fieldname) => {
			const field = frappe.meta.get_docfield("Payroll Accrual", fieldname);
			if (field) {
				field.in_standard_filter = 1;
				if (fieldname === "pay_period") field.label = __("Місяць");
			}
		});
	},
};
