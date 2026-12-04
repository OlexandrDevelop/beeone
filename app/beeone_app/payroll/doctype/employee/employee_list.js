// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Employee list (ZAR-012): columns, order by name, filters by state, department and organization.
frappe.listview_settings["Employee"] = {
	add_fields: ["employee_number", "title", "organization", "department", "position", "state"],
	hide_name_column: true,
	order_by: "title asc",
	filters: [],
	onload(listview) {
		["state", "department", "organization"].forEach((fieldname) => {
			const field = frappe.meta.get_docfield("Employee", fieldname);
			if (field) field.in_standard_filter = 1;
		});
	},
};
