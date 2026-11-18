// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// KOM-131: visibility and availability of the Accounting Policy key fields.
// Source: docs/компанія/облікова-політика.md (Форма запису).
frappe.ui.form.on("Accounting Policy", {
	onload(frm) {
		const ctx = frm.doc.__create_context || {};
		if (frm.is_new() && ctx.organization && frm.doc.organization !== ctx.organization) {
			frm.set_value("organization", ctx.organization);
		}
	},
	async refresh(frm) {
		// organization is shown only with "Accounting by several organizations"
		const { message } = await frappe.call({
			method: "hivefirm.company.doctype.accounting_policy.accounting_policy_form.organization_visible",
		});
		frm.toggle_display("organization", !!message);
		// key fields of a saved record are read-only: a new record is created to change the date
		const saved = !frm.is_new();
		frm.set_df_property("organization", "read_only", saved ? 1 : 0);
		frm.set_df_property("valid_from", "read_only", saved ? 1 : 0);
	},
});
