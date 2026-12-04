// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Business Unit form (KOM-076): the parent is chosen among groups only; a group shows
// only «Найменування» and «Група» (depends_on in the doctype).
frappe.ui.form.on("Business Unit", {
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
