// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Additional Attribute Kind list (KOM-144): columns code, title, scope, required; scope is a standard filter;
// the picker is limited to the scope of the opener object (filters.scope) and hides disabled kinds.
frappe.listview_settings["Additional Attribute Kind"] = {
	add_fields: ["code", "title", "scope", "required", "disabled", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",

	get_form_link_filters(doctype, frm) {
		const filters = { disabled: 0 };
		const scope = frm && frm.doc && frm.doc.scope;
		if (scope) filters.scope = scope;
		return filters;
	},
};
