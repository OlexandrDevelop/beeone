// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Bank Account form (KOM-095): command «Зробити основним» writes the account as the main one of its owner.
var BANK_ACCOUNT = "beeone_app.company.doctype.bank_account.bank_account";

frappe.ui.form.on("Bank Account", {
	refresh(frm) {
		frm.trigger("add_report_button");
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

	// «Залишки і обороти»: only for an organization account
	add_report_button(frm) {
		if (frm.is_new() || frm.doc.owner_type !== "organization") return;
		frm.add_custom_button(__("Balances and Turnovers"), () => {
			frappe.call({
				method: `${BANK_ACCOUNT}.get_report_filters`,
				args: { name: frm.doc.name },
				callback(r) {
					if (!r.message || !Object.keys(r.message).length) return;
					frappe.route_options = r.message;
					frappe.set_route("query-report", "Cash Balance Report");
				},
			});
		});
	},
});
