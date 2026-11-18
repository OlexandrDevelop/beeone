// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// User Default form (KOM-164): the command «Мої налаштування» opens (creating on the first call) the record of the current user.
const COMPANY_API = "hivefirm.company.api";

window.hivefirm = window.hivefirm || {};
hivefirm.open_my_defaults = function () {
	frappe.call({
		method: `${COMPANY_API}.my_defaults`,
		callback: (r) => r.message && frappe.set_route("Form", "User Default", r.message.name),
	});
};

frappe.ui.form.on("User Default", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.user === frappe.session.user) return;
		frm.add_custom_button(__("My Settings"), () => hivefirm.open_my_defaults());
	},
});
