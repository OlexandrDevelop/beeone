// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Additional Attribute Kind list (KOM-144): columns code, title, scope, required; scope is a standard filter;
// the picker is limited to the scope of the opener object (filters.scope) and hides disabled kinds.
frappe.listview_settings["Additional Attribute Kind"] = {
	add_fields: ["code", "title", "scope", "required", "disabled", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",

	// «types_display» is calculated: fetch it for the loaded rows and render once more
	refresh(listview) {
		const rows = listview.data || [];
		if (!rows.length || rows.every((d) => "types_display" in d && d.types_display !== undefined)) return;
		frappe.call({
			method: "beeone_app.company.doctype.additional_attribute_kind.additional_attribute_kind.get_types_display",
			args: { names: rows.map((d) => d.name) },
			callback: (r) => {
				const map = r.message || {};
				rows.forEach((d) => (d.types_display = map[d.name] || ""));
				listview.render();
			},
		});
	},

	get_form_link_filters(doctype, frm) {
		const filters = { disabled: 0 };
		const scope = frm && frm.doc && frm.doc.scope;
		if (scope) filters.scope = scope;
		return filters;
	},
};
