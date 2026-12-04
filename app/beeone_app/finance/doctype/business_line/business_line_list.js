// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Business Line list (FIN-453): columns title, is_overhead; sorted by title;
// elements marked for deletion are shown struck through.
frappe.listview_settings["Business Line"] = {
	add_fields: ["title", "is_overhead", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",

	formatters: {
		title(value, df, doc) {
			const text = frappe.utils.escape_html(value || "");
			return doc && doc.deletion_mark ? `<s>${text}</s>` : text;
		},
	},

	// Picker for documents with expenses: all except marked for deletion.
	// Documents with income use beeone_app.finance.business_line_picker_filters("income").
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};

frappe.provide("beeone_app.finance");

// Filters of the picker by document kind: income hides overhead lines (FIN-452 business_line_filters).
beeone_app.finance.business_line_picker_filters = function (kind) {
	const filters = { deletion_mark: 0 };
	if (kind === "income") filters.is_overhead = 0;
	return filters;
};
