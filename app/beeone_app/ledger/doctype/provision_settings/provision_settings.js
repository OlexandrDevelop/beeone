// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-217: Provision Settings form — choices of the fields.
// Source: docs/бухоблік/налаштування-резервів.md (Обмеження вибору, Форми).
frappe.ui.form.on("Provision Settings", {
	setup(frm) {
		frm.set_query("reserve_release_item", () => ({ filters: { item_kind: "income", is_group: 0, deletion_mark: 0 } }));
		frm.set_query("vacation_expense_item", () => ({ filters: { is_group: 0, deletion_mark: 0 } }));
		frm.set_query("warranty_expense_item", () => ({ filters: { item_kind: "expense", is_group: 0, deletion_mark: 0 } }));
		frm.set_query("contract", "doubtful_debts", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			return { filters: row.counterparty ? { counterparty: row.counterparty } : {} };
		});
		frm.set_query("settlement_document", "doubtful_debts", (doc, cdt, cdn) => {
			const row = locals[cdt][cdn];
			return {
				query: "beeone_app.ledger.doctype.provision_settings.provision_settings_form.settlement_documents",
				filters: {
					organization: doc.organization,
					counterparty: row.counterparty,
					settlement_document_type: row.settlement_document_type,
				},
			};
		});
	},
	refresh(frm) {
		// the organization is chosen among the organizations with the ledger (server choice) and is read-only after the save
		frm.set_df_property("organization", "read_only", frm.is_new() ? 0 : 1);
	},
});
