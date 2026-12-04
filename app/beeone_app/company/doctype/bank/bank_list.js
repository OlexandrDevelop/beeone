// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Bank list (KOM-041): columns, «Лише діючі» by default, update command, picker filters;
// command «Створити контрагента банку» on the item form.
const BANK_LIST = "beeone_app.company.doctype.bank.bank_list";
const BANK_ACTIONS = "beeone_app.company.doctype.bank.bank_actions";
const CLASSIFIER_BANK_LIST = "beeone_app.company.doctype.bank.classifier_import";

frappe.listview_settings["Bank"] = {
	add_fields: ["mfo", "title", "city", "swift", "is_active", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",

	onload(listview) {
		// «Лише діючі» is on by default
		if (!listview.filter_area.exists(["Bank", "is_active", "=", 0]) && !frappe.route_options) {
			listview.filter_area.add([["Bank", "is_active", "=", 1]]);
		}
		frappe.call({
			method: `${BANK_LIST}.get_commands`,
			callback: (r) => {
				const cmd = (r.message || []).find((c) => c.label === "Оновити з класифікатора");
				if (cmd && cmd.available) {
					listview.page.add_inner_button(__("Update from Classifier"), () =>
						frappe.call({
							method: `${CLASSIFIER_BANK_LIST}.update_classifier`,
							freeze: true,
							callback: () => listview.refresh(),
						})
					);
				}
			},
		});
	},

	// Picker: banks not marked for deletion; only active ones when an account is being created.
	get_form_link_filters(doctype, frm) {
		const filters = { deletion_mark: 0 };
		if (frm && frm.is_new && frm.is_new() && frm.doctype === "Bank Account") filters.is_active = 1;
		return filters;
	},
};

frappe.ui.form.on("Bank", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.counterparty) return;
		frm.add_custom_button(__("Create Bank Counterparty"), () =>
			frappe.call({
				method: `${BANK_ACTIONS}.create_counterparty`,
				args: { bank: frm.doc.name },
				callback: (r) => r.message && frm.reload_doc(),
			})
		);
	},
});
