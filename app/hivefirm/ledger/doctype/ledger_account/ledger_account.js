// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.ui.form.on("Ledger Account", {
	setup(frm) {
		frm.hivefirm_field_groups = {
			"Основне": ["code", "account_name", "parent_account", "account_kind"],
			"Ознаки обліку": ["off_balance", "quantity_accounting", "currency_accounting"],
			"Субконто": ["subconto"],
			"Опис": ["description"],
		};
	},
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Create Subaccount"), () => {
			frappe.new_doc("Ledger Account", {}, (doc) => {
				doc.__create_context = { parent: frm.doc.name };
				doc.parent_account = frm.doc.name;
				doc.code = frm.doc.name;
			});
		});
		frm.add_custom_button(__("Account Card"), () => {
			frappe.set_route("query-report", "Ledger Account Card", { account: frm.doc.name });
		});
		frm.add_custom_button(__("Account Turnover Balance"), () => {
			frappe.set_route("query-report", "Ledger Account Trial Balance", { account: frm.doc.name });
		});
	},
});
