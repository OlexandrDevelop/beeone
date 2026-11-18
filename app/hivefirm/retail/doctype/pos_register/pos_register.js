// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// POS Register (ROZ-040): header behaviour is server-side (pos_register_form.py, driven by hivefirm_forms.js).
// Client only: the code is filled on the first save, the currency is fixed to the national one.
frappe.ui.form.on("POS Register", {
	refresh(frm) {
		frm.set_df_property("code", "read_only", 1);
		frm.set_df_property("currency", "read_only", 1);
	},
});
