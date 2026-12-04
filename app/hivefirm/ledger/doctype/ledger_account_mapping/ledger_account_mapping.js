// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-043: visibility of the Ledger Account Mapping fields and the title of the object column.
// Source: docs/бухоблік/рахунки-обліку.md (Форма запису).
const OBJECT_TITLES = {
	stock: "Номенклатура / категорія",
	revenue: "Номенклатура / категорія",
	cost_of_sales: "Номенклатура / категорія",
	consigned_stock: "Номенклатура / категорія",
	settlements: "Контрагент / договір",
	advances: "Контрагент / договір",
	income_expense: "Стаття",
	payroll_expense: "Підрозділ / вид нарахування",
};

frappe.ui.form.on("Ledger Account Mapping", {
	onload(frm) {
		const ctx = frm.doc.__create_context || {};
		if (frm.is_new() && ctx.account_purpose && !frm.doc.account_purpose) {
			frm.set_value("account_purpose", ctx.account_purpose);
		}
	},
	refresh(frm) {
		frm.trigger("toggle_fields");
	},
	account_purpose(frm) {
		frm.trigger("toggle_fields");
	},
	async toggle_fields(frm) {
		const purpose = frm.doc.account_purpose;
		frm.toggle_display("warehouse", ["stock", "consigned_stock"].includes(purpose));
		frm.toggle_display("expense_element", purpose === "income_expense");
		frm.set_df_property("object", "label", __(OBJECT_TITLES[purpose] || "Object"));
		const [orgs, multi] = await Promise.all([
			frappe.db.count("Organization"),
			frappe.db.get_single_value("HiveFirm Settings", "use_multi_currency"),
		]);
		frm.toggle_display("organization", orgs > 1);
		frm.toggle_display(
			"currency_account",
			["settlements", "advances"].includes(purpose) && !!multi
		);
	},
});
