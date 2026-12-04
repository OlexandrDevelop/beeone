// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// User form (KOM-160): tabs «Основне», «Налаштування», «Доступ»; commands; settings tab = User Default.
const USER_EXT = "beeone_app.company.user_ext";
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
		add_manager_pin_button(frm);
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

// «PIN керівника касира» (right `cashier_manager_pin`, docs/роздріб/робоче-місце-касира.md): the manager sets it for
// oneself, an administrator for any manager; 4–6 digits, the server keeps only the hash and never returns it
const MANAGER_PIN = "beeone_app.retail.manager_pin";

function add_manager_pin_button(frm) {
	const admin = frappe.user.has_role("Адміністратор") || frappe.user.has_role("System Manager");
	if (frm.doc.name !== frappe.session.user && !admin) return;
	frappe.call({ method: `${MANAGER_PIN}.pin_state`, args: { user: frm.doc.name } }).then((r) => {
		const pin = r.message || {};
		if (!pin.has_right) return;
		frm.add_custom_button(pin.has_pin ? __("Змінити PIN керівника") : __("Встановити PIN керівника"), () => manager_pin_dialog(frm, pin.has_pin));
	});
}

function manager_pin_dialog(frm, has_pin) {
	const d = new frappe.ui.Dialog({
		title: __("PIN керівника касира"),
		fields: [
			{ fieldname: "pin", fieldtype: "Password", label: __("Новий PIN (4–6 цифр)"), reqd: 1 },
			{ fieldname: "repeat", fieldtype: "Password", label: __("Повторіть PIN"), reqd: 1 },
		],
		primary_action_label: __("Зберегти"),
		primary_action: (v) => {
			if (!/^\d{4,6}$/.test(v.pin || "")) return frappe.msgprint(__("PIN керівника — від 4 до 6 цифр"));
			if (v.pin !== v.repeat) return frappe.msgprint(__("PIN не збігаються"));
			frappe.call({ method: `${MANAGER_PIN}.set_manager_pin`, args: { user: frm.doc.name, pin: v.pin } }).then(() => {
				d.hide();
				frappe.show_alert({ message: __("PIN керівника збережено"), indicator: "green" });
				frm.reload_doc();
			});
		},
		secondary_action_label: has_pin ? __("Видалити PIN") : undefined,
		secondary_action: has_pin
			? () => frappe.call({ method: `${MANAGER_PIN}.remove_manager_pin`, args: { user: frm.doc.name } }).then(() => {
				d.hide();
				frm.reload_doc();
			})
			: undefined,
	});
	["pin", "repeat"].forEach((f) => d.fields_dict[f].$input.attr({ inputmode: "numeric", maxlength: 6, autocomplete: "new-password" }));
	d.show();
}
