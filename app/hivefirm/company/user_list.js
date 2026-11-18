// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// User list (KOM-160): columns, only active users by default, sorted by full name.
frappe.listview_settings["User"] = {
	add_fields: ["full_name", "email", "employee", "enabled", "access_groups_display"],
	hide_name_column: true,
	order_by: "full_name asc",

	onload(listview) {
		const has_enabled = listview.filter_area.exists("enabled");
		if (!has_enabled && !frappe.route_options) {
			listview.filter_area.add([[listview.doctype, "enabled", "=", 1]]);
		}
	},

	// Picker: full name and employee, active users only (the server query also drops Administrator and Guest).
	get_form_link_filters() {
		return { enabled: 1, name: ["not in", ["Administrator", "Guest"]] };
	},
};
