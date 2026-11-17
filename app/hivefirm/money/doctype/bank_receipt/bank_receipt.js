// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-140: visibility of the header fields — the organization by use_multiple_organizations,
// the rate and multiplicity by use_multi_currency and a currency other than the accounting one.
frappe.ui.form.on("Bank Receipt", {
	refresh(frm) {
		frm.trigger("toggle_header_fields");
	},
	currency(frm) {
		frm.trigger("toggle_header_fields");
	},
	bank_account(frm) {
		frm.trigger("toggle_header_fields");
	},
	async toggle_header_fields(frm) {
		const get = (name) => frappe.db.get_single_value("HiveFirm Settings", name);
		const [multi_org, multi_currency, accounting_currency] = await Promise.all([
			get("use_multiple_organizations"),
			get("use_multi_currency"),
			get("accounting_currency"),
		]);
		const foreign = !!frm.doc.currency && frm.doc.currency !== accounting_currency;
		frm.toggle_display("organization", !!multi_org);
		frm.toggle_display(["exchange_rate", "exchange_multiplicity"], !!multi_currency && foreign);
		frm.set_df_property("currency", "read_only", 1);
	},
});
