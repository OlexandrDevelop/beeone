// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// POS Register (ROZ-040, ROZ-044): header behaviour is server-side (pos_register_form.py, driven by hivefirm_forms.js).
// Client only: the code is filled on the first save, the currency is fixed to the national one,
// the commands open the workplace page and the shift.
frappe.ui.form.on("POS Register", {
	refresh(frm) {
		frm.set_df_property("code", "read_only", 1);
		frm.set_df_property("currency", "read_only", 1);
		if (frm.is_new() || frm.doc.deletion_mark) return;
		frm.add_custom_button(__("Open Workplace"), () => {
			frappe.route_options = { pos_register: frm.doc.name };
			frappe.set_route("pos-workplace");
		});
		frm.add_custom_button(__("Open Shift"), () => {
			frappe.call({
				method: "hivefirm.retail.shift_service.open_shift",
				args: { pos_register: frm.doc.name },
				freeze: true,
				callback: (r) => {
					if (r.message) frappe.set_route("Form", "POS Shift", r.message.name || r.message);
				},
			});
		});
	},
});
