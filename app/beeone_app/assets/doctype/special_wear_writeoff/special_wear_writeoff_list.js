// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Special Wear Writeoff list (MAI-072): date, number, holder (employee or department), reason;
// filters — period, organization, holder; sorted by date descending; colour by state.
// The «Allocation» tab belongs to the document form.
frappe.listview_settings["Special Wear Writeoff"] = {
	add_fields: ["posting_date", "posting_time", "organization", "employee", "department", "reason", "docstatus", "deletion_mark"],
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
					listview.filter_area.add([["Special Wear Writeoff", "posting_date", "between", [value[0], value[1]]]]);
				}
			},
		});
	},

	get_indicator(doc) {
		if (doc.deletion_mark) return [__("Marked for deletion"), "red", "deletion_mark,=,1"];
		if (doc.docstatus === 1) return [__("Posted"), "green", "docstatus,=,1"];
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		return [__("Draft"), "orange", "docstatus,=,0"];
	},

	formatters: {
		// the holder column: an employee wins over a department
		employee(value, df, doc) {
			return frappe.utils.escape_html((doc && (doc.employee || doc.department)) || value || "");
		},
	},
};
