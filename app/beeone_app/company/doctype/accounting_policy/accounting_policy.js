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
			method: "beeone_app.company.doctype.accounting_policy.accounting_policy_form.organization_visible",
		});
		frm.toggle_display("organization", !!message);
		// key fields of a saved record are read-only: a new record is created to change the date
		const saved = !frm.is_new();
		frm.set_df_property("organization", "read_only", saved ? 1 : 0);
		frm.set_df_property("valid_from", "read_only", saved ? 1 : 0);
		toggle_tax_fields(frm);
	},
	tax_system(frm) {
		toggle_tax_fields(frm);
	},
});

// KOM-133: the single tax rate is shown for group 3 only; VAT payer is locked for groups 1 and 2
function toggle_tax_fields(frm) {
	const system = frm.doc.tax_system;
	frm.toggle_display("single_tax_rate", system === "simplified_3");
	frm.set_df_property("vat_payer", "read_only", ["simplified_1", "simplified_2"].includes(system) ? 1 : 0);
}
