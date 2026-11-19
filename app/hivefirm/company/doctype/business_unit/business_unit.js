// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Business Unit form (KOM-076): the parent is chosen among groups only; a group shows
// only «Найменування» and «Група» (depends_on in the doctype).
frappe.ui.form.on("Business Unit", {
	setup(frm) {
		frm.set_query("parent_business_unit", () => ({ filters: { is_group: 1, deletion_mark: 0 } }));
	},
});
