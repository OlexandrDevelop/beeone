// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Customs Import Declaration (ZAK-048): the form command «Заповнити за накладними».
// The server fills the rows as `fill_from_receipts` (ZAK-044); the form takes the result into «Товари».
frappe.provide("beeone_app.purchases");

beeone_app.purchases.CUSTOMS_FORM = "beeone_app.purchases.doctype.customs_import_declaration.customs_import_declaration_form";

frappe.ui.form.on("Customs Import Declaration", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.add_custom_button(__("Заповнити за накладними"), () => beeone_app.purchases.customs_fill_by_receipts(frm), __("Actions"));
	},
});

beeone_app.purchases.customs_fill_by_receipts = function (frm) {
	if (!frm.doc.organization || !frm.doc.supplier) {
		frappe.msgprint(__("Вкажіть організацію та постачальника"));
		return;
	}
	frappe.call({
		method: `${beeone_app.purchases.CUSTOMS_FORM}.fill_from_receipts`,
		args: {
			organization: frm.doc.organization,
			supplier: frm.doc.supplier,
			posting_date: frm.doc.posting_date,
			declaration: frm.is_new() ? null : frm.doc.name,
		},
		callback(r) {
			const rows = r.message || [];
			if (!rows.length) {
				frappe.msgprint(__("Немає проведених накладних постачальника без декларації"));
				return;
			}
			frm.clear_table("goods");
			rows.forEach((values) => Object.assign(frm.add_child("goods"), values));
			frm.dirty();
			frm.refresh_field("goods");
		},
	});
};
