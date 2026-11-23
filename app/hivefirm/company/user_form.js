// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// User form (KOM-160): tabs «Основне», «Налаштування», «Доступ»; commands; settings tab = User Default.
const USER_EXT = "hivefirm.company.user_ext";
const SETTINGS_FIELDS = [
	"organization", "warehouse", "department", "cash_box", "bank_account", "sale_price_type", "purchase_price_type",
];
const prefixed = (field) => `ud_${field}`;

frappe.ui.form.on("User", {
	refresh(frm) {
		frm.set_df_property("access_groups_display", "read_only", 1);
		frm.set_df_property("roles", "read_only", 1);
		if (frm.is_new()) return;
		// the record of the defaults may not exist yet: a new one for the user, not «not found»
		frm.add_custom_button(__("User Settings"), () =>
			frappe.db.exists("User Default", frm.doc.name).then((exists) =>
				exists
					? frappe.set_route("Form", "User Default", frm.doc.name)
					: frappe.new_doc("User Default", { user: frm.doc.name })
			)
		);
		frm.add_custom_button(__("Open Access Groups"), () => frappe.set_route("List", "Access Group", { user: frm.doc.name }));
		load_settings_tab(frm);
	},

	after_save(frm) {
		save_settings_tab(frm);
	},
});

function load_settings_tab(frm) {
	frappe.call({
		method: `${USER_EXT}.get_user_defaults_tab`,
		args: { user: frm.doc.name },
		callback: (r) => {
			const values = r.message || {};
			SETTINGS_FIELDS.forEach((field) => {
				frm.doc[prefixed(field)] = values[field] || null;
				frm.refresh_field(prefixed(field));
			});
			frm._settings_loaded = JSON.stringify(values);
		},
	});
}

function save_settings_tab(frm) {
	if (frm._settings_loaded === undefined) return;
	const values = Object.fromEntries(SETTINGS_FIELDS.map((f) => [f, frm.doc[prefixed(f)] || null]));
	if (JSON.stringify(values) === frm._settings_loaded) return;
	frappe.call({
		method: `${USER_EXT}.save_user_defaults_tab`,
		args: { user: frm.doc.name, values },
		callback: (r) => {
			frm._settings_loaded = JSON.stringify(r.message || values);
		},
	});
}
