// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Fiscal Device Setting list (ROZ-025): columns, filters, search, marked-for-deletion hidden by default.
frappe.listview_settings["Fiscal Device Setting"] = {
	add_fields: ["title", "provider", "fiscal_number", "organization", "connection_state", "deletion_mark"],
	hide_name_column: true,
	filters: [["deletion_mark", "=", 0]],

	// Picker: title, provider; search by title and fiscal number (search_fields of the DocType).
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};
