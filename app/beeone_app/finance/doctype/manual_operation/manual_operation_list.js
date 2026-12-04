// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Manual Operation list (FIN-479): columns date, number, content, amount; filters period and organization;
// sorted by date descending; colour by state (draft / posted / marked for deletion).
frappe.listview_settings["Manual Operation"] = {
	add_fields: ["posting_date", "posting_time", "organization", "content", "total_amount", "docstatus", "deletion_mark"],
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
					listview.filter_area.add([["Manual Operation", "posting_date", "between", [value[0], value[1]]]]);
				}
			},
		});
	},

	get_indicator(doc) {
		if (doc.deletion_mark) return [__("Marked for deletion"), "red", "deletion_mark,=,1"];
		if (doc.docstatus === 1) return [__("Posted"), "green", "docstatus,=,1"];
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		return [__("Not posted"), "orange", "docstatus,=,0"];
	},

	formatters: {
		total_amount(value) {
			return format_currency(value || 0);
		},
		content(value, df, doc) {
			const text = frappe.utils.escape_html(value || "");
			return doc && doc.deletion_mark ? `<s>${text}</s>` : text;
		},
	},
};
