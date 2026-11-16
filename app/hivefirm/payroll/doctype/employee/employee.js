// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stub commands: the real hire / transfer / dismiss actions arrive in ZAR-020.
frappe.ui.form.on("Employee", {
	refresh(frm) {
		if (frm.is_new()) return;
		const stub = () => frappe.msgprint(__("Not implemented yet"));
		frm.add_custom_button(__("Hire Employee"), stub);
		frm.add_custom_button(__("Transfer Employee"), stub);
		frm.add_custom_button(__("Dismiss"), stub);
	},
});
