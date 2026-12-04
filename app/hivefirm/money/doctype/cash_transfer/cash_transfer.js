// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-245/246: visibility of the header fields — the organization by use_multiple_organizations,
// the target currency, rate and multiplicity at different currencies, target_amount read-only at the same currency, the date read-only in a closed period.
frappe.ui.form.on("Cash Transfer", {
	refresh(frm) {
		frm.trigger("toggle_header_fields");
	},
	source_kind(frm) {
		frm.trigger("toggle_header_fields");
	},
	target_kind(frm) {
		frm.trigger("toggle_header_fields");
	},
	source_currency(frm) {
		frm.trigger("toggle_header_fields");
	},
	target_currency(frm) {
		frm.trigger("toggle_header_fields");
	},
	async toggle_header_fields(frm) {
		const multi_org = await frappe.db.get_single_value("HiveFirm Settings", "use_multiple_organizations");
		frm.toggle_display("organization", !!multi_org);
		for (const side of ["source", "target"]) {
			const kind = frm.doc[`${side}_kind`];
			frm.toggle_display(`${side}_cash_box`, kind === "cash");
			frm.toggle_display(`${side}_bank_account`, kind === "bank");
		}
		const different = !!frm.doc.source_currency && frm.doc.source_currency !== frm.doc.target_currency;
		frm.toggle_display(["target_currency", "exchange_rate", "exchange_multiplicity"], different);
		frm.set_df_property("target_amount", "read_only", different ? 0 : 1);
		frm.set_df_property("source_currency", "read_only", 1);
		frm.set_df_property("target_currency", "read_only", 1);
		// the date is read-only when the period is closed
		const closed = await frappe.xcall("hivefirm.core.periods.is_closed", { date: frm.doc.posting_date, organization: frm.doc.organization }).catch(() => false);
		frm.set_df_property("posting_date", "read_only", closed ? 1 : 0);
	},
});
