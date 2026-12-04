// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Loan Interest Accrual list (GRO-346): date, number, organization, total; filters — organization, period (date range).
// States are the standard platform ones: Чернетка → Проведено → Скасовано (by docstatus).
frappe.listview_settings["Loan Interest Accrual"] = {
	add_fields: ["posting_date", "organization", "total_amount", "docstatus"],
	hide_name_column: false,
	order_by: "posting_date desc, posting_time desc, creation desc",
	get_indicator(doc) {
		if (doc.docstatus === 1) return [__("Проведено"), "green", "docstatus,=,1"];
		if (doc.docstatus === 2) return [__("Скасовано"), "red", "docstatus,=,2"];
		return [__("Чернетка"), "orange", "docstatus,=,0"];
	},
	onload() {
		["posting_date", "organization"].forEach((fieldname) => {
			const field = frappe.meta.get_docfield("Loan Interest Accrual", fieldname);
			if (field) {
				field.in_standard_filter = 1;
				if (fieldname === "posting_date") field.label = __("Період");
			}
		});
	},
};
