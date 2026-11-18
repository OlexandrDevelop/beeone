// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Bank Account form (KOM-095): command «Зробити основним» writes the account as the main one of its owner.
const BANK_ACCOUNT = "hivefirm.company.doctype.bank_account.bank_account";

frappe.ui.form.on("Bank Account", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.is_closed || frm.doc.deletion_mark || (frm.doc.__onload || {}).is_main) return;
		frm.add_custom_button(__("Зробити основним"), () => {
			frappe.call({
				method: `${BANK_ACCOUNT}.make_main`,
				args: { name: frm.doc.name },
				callback() {
					frm.reload_doc();
				},
			});
		});
	},
});
