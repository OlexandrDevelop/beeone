// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Tax Invoice Adjustment form: «Сформувати XML» downloads the J1201216 file of a posted adjustment for ЄРПН
// (docs/пдв/розрахунок-коригування.md, vat/integrations/erpn.py).
frappe.ui.form.on("Tax Invoice Adjustment", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.docstatus !== 1) return;
		frm.add_custom_button(__("Сформувати XML"), () => {
			const args = new URLSearchParams({ doctype: frm.doctype, name: frm.doc.name });
			window.open(`/api/method/beeone_app.vat.integrations.erpn.download_xml?${args}`);
		});
	},
});
