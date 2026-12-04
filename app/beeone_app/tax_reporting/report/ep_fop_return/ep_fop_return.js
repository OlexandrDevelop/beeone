frappe.query_reports["EP FOP Return"] = {
	filters: [
		{"fieldname": "organization", "fieldtype": "Link", "options": "Organization", "reqd": 1, "label": __("Organization")},
		{"fieldname": "group", "fieldtype": "Select", "options": "\nep_group_1\nep_group_2\nep_group_3_3pct\nep_group_3_5pct", "read_only": 1, "label": __("Group")},
		{"fieldname": "year", "fieldtype": "Int", "reqd": 1, "label": __("Year"), "default": Number(frappe.datetime.get_today().slice(0, 4))},
		{"fieldname": "period_number", "fieldtype": "Int", "reqd": 1, "label": __("Period Number"), "default": Math.floor((Number(frappe.datetime.get_today().slice(5, 7)) - 1) / 3) + 1},
		{"fieldname": "report_type", "fieldtype": "Select", "options": "original\nnew_original\ncorrecting", "default": "original", "reqd": 1, "label": __("Report Type")}
	]
};
