// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Additional Attribute Kind form (KOM-144): tabs «Основне», «Типи значення», «Значення зі списку».
// The «Значення зі списку» table is shown only while the type List is among the value types.
frappe.ui.form.on("Additional Attribute Kind", {
	refresh(frm) {
		frm.trigger("toggle_list_values");
	},
	toggle_list_values(frm) {
		const has_list = (frm.doc.value_types || []).some((r) => r.value_type === "List");
		frm.toggle_display("list_values", has_list);
	},
});

frappe.ui.form.on("Characteristic Value Type", {
	value_type(frm) {
		frm.trigger("toggle_list_values");
	},
	value_types_remove(frm) {
		frm.trigger("toggle_list_values");
	},
});
