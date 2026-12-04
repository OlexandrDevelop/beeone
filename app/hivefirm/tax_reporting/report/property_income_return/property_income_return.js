frappe.query_reports["Property Income Return"] = {
	filters: [
		{"fieldname": "organization", "fieldtype": "Link", "options": "Organization", "reqd": 1, "label": __("Organization")},
		{"fieldname": "year", "fieldtype": "Int", "reqd": 1, "label": __("Year"), "default": Number(frappe.datetime.get_today().slice(0, 4))},
		{"fieldname": "report_type", "fieldtype": "Select", "options": "original\nnew_original\ncorrecting", "default": "original", "reqd": 1, "label": __("Report Type")}
	]
};
