// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Print Format list (KOM-176): columns doc_type, name, standard, disabled; filter by document type.
frappe.listview_settings["Print Format"] = {
	add_fields: ["doc_type", "standard", "disabled"],
	order_by: "doc_type asc, name asc",

	onload(listview) {
		// the standard filter «Document Type» already exists when doc_type is in_standard_filter: a second field
		// with the same fieldname made the two fields rewrite each other's filter in an endless loop (page froze)
		if (listview.page.fields_dict.doc_type) return;
		listview.page.add_field({
			fieldname: "doc_type",
			label: __("Document Type"),
			fieldtype: "Link",
			options: "DocType",
			change() {
				const value = this.get_value() || "";
				const current = (listview.filter_area.get() || []).find((f) => f[1] === "doc_type" && f[2] === "=");
				if ((current ? current[3] : "") === value) return;
				listview.filter_area.remove("doc_type");
				if (value) listview.filter_area.add([[listview.doctype, "doc_type", "=", value]]);
			},
		});
	},

	get_indicator(doc) {
		if (doc.disabled) return [__("Disabled"), "grey", "disabled,=,1"];
		if (doc.standard === "Yes") return [__("Standard"), "blue", "standard,=,Yes"];
		return [__("Custom"), "green", "standard,=,No"];
	},
};
