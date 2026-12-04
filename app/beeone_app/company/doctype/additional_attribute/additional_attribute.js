// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Additional Attribute (set) form (KOM-151): «Підбір видів» on the table of attributes.
var ATTRIBUTE_SET = "beeone_app.company.doctype.additional_attribute.additional_attribute";

frappe.ui.form.on("Additional Attribute", {
	refresh(frm) {
		if (frm.is_new() || !frm.doc.scope) return;
		frm.fields_dict.attributes?.grid?.add_custom_button(__("Pick Kinds"), () => pick_kinds(frm));
		// rows are reordered by dragging
		frm.fields_dict.attributes?.grid?.wrapper?.find(".sortable-handle").css("cursor", "move");
	},
});

function pick_kinds(frm) {
	new frappe.ui.form.MultiSelectDialog({
		doctype: "Additional Attribute Kind",
		target: frm,
		setters: {},
		add_filters_group: 0,
		get_query() {
			const taken = (frm.doc.attributes || []).map((r) => r.attribute_kind).filter(Boolean);
			const filters = { scope: frm.doc.scope, disabled: 0 };
			if (taken.length) filters.name = ["not in", taken];
			return { filters };
		},
		action(selections) {
			frappe.call({
				method: `${ATTRIBUTE_SET}.pick_kinds`,
				args: { set_name: frm.doc.name, kinds: selections },
				freeze: true,
				callback(r) {
					cur_dialog && cur_dialog.hide();
					frappe.show_alert({ message: __("Added: {0}", [r.message || 0]), indicator: "green" });
					frm.reload_doc();
				},
			});
		},
	});
}
