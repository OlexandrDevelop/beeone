// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Tax Invoice form (PDV-06): a registered invoice is read-only (docs/пдв/податкова-накладна.md, «Статуси»: «для зареєстрованої
// ПН редагування заборонене»); the command «Зареєструвати вручну» for the receipt that came outside the program;
// «Сформувати XML» downloads the J1201016 file for ЄРПН (vat/integrations/erpn.py).
frappe.ui.form.on("Tax Invoice", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Сформувати XML"), () => download_erpn_xml(frm));
		}
		if (frm.doc.erpn_status === "registered") {
			frm.fields.forEach((field) => {
				if (field.df.fieldtype !== "Section Break" && field.df.fieldtype !== "Column Break" && field.df.fieldtype !== "Tab Break") {
					frm.set_df_property(field.df.fieldname, "read_only", 1);
				}
			});
			return;
		}
		if (frm.doc.docstatus === 1 && (frappe.user.has_role("Керівник податкового обліку") || frappe.session.user === "Administrator")) {
			// the group «Status» is the menu «Document status» of the form head
			frm.add_custom_button(__("Зареєструвати вручну"), () => register_manually(frm), __("Status"));
		}
	},
});

function register_manually(frm) {
	frappe.prompt(
		[
			{ fieldname: "erpn_reg_number", fieldtype: "Data", label: __("Реєстраційний номер ЄРПН"), reqd: 1 },
			{ fieldname: "erpn_reg_date", fieldtype: "Datetime", label: __("Дата реєстрації"), reqd: 1, default: frappe.datetime.now_datetime() },
		],
		(values) =>
			frappe.call({
				method: "beeone_app.vat.doctype.tax_invoice.tax_invoice.register_manually",
				args: { name: frm.doc.name, ...values },
				freeze: true,
				callback: () => frm.reload_doc(),
			}),
		__("Зареєструвати вручну"),
		__("Зареєструвати")
	);
}

function download_erpn_xml(frm) {
	const args = new URLSearchParams({ doctype: frm.doctype, name: frm.doc.name });
	window.open(`/api/method/beeone_app.vat.integrations.erpn.download_xml?${args}`);
}
