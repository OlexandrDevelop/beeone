// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Business Unit form (KOM-076): the parent is chosen among groups only; a group shows
// only «Найменування» and «Група» (depends_on in the doctype).
// T-2938: the form is named by the kind of the unit (a warehouse, a store, a department) and shows its type no more:
// the type comes from the list the unit is created in. The fields of the kind are shown by depends_on of the doctype.
const KIND_TITLES = {
	warehouse: { one: __("Склад"), new: __("Новий склад") },
	retail_store: { one: __("Магазин"), new: __("Новий магазин") },
	department: { one: __("Підрозділ"), new: __("Новий підрозділ") },
};

frappe.ui.form.on("Business Unit", {
	refresh(frm) {
		const kind = KIND_TITLES[frm.doc.unit_type];
		// the window of the shell takes the title and the kind from the form (windows.js refresh_title)
		frm.beeone_title = frm.is_new() ? (frm.doc.is_group ? __("Нова група") : kind && kind.new) : null;
		frm.beeone_subtitle = frm.doc.is_group ? __("Група") : kind && kind.one;
		if (frm.doc.is_group) return;
		frm.set_df_property("unit_type", "hidden", kind ? 1 : 0);
		if (!kind) return;
		// the head of the form already drew its title before this handler: draw it again with the kind of the unit
		if (frm.is_new() && frm.toolbar) {
			frm.toolbar.set_title();
			frm.page.clear_indicator();
		}
	},

	setup(frm) {
		frm.set_query("parent_business_unit", () => ({ filters: { is_group: 1, deletion_mark: 0 } }));
		frm.set_query("tax_object_type", () => ({ query: "beeone_app.tax_reporting.forms.objects_20opp.object_types" }));
	},
	// a new document has no __onload from the server: the options that show the order scheme and the bins are read here
	onload(frm) {
		if (!frm.is_new() || frm.doc.__onload) return;
		frm.doc.__onload = {};
		["use_order_scheme", "use_storage_bins"].forEach((name) => {
			frappe.db.get_single_value("BeeOne Settings", name).then((value) => {
				frm.doc.__onload[`${name}_option`] = value ? 1 : 0;
				frm.refresh_fields();
			});
		});
	},
});
