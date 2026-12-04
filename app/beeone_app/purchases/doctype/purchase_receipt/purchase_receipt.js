// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Заповнити за замовленням» over «Запаси» (прибуткова-накладна.md «Форми», А6з), T-2549.
frappe.ui.form.on("Purchase Receipt", {
	refresh(frm) {
		const grid = frm.fields_dict.inventory && frm.fields_dict.inventory.grid;
		if (!grid) return;
		const label = __("Заповнити за замовленням");
		const shown = frm.doc.docstatus === 0;
		if (!grid.custom_buttons[label] && shown) {
			grid.add_custom_button(label, () => {
				if (!frm.doc.supplier_order) return frappe.msgprint(__("Вкажіть замовлення постачальнику"));
				frappe
					.xcall("beeone_app.purchases.doctype.purchase_receipt.purchase_receipt_basis.fill_by_order", { doc: frm.doc })
					.then((doc) => {
						frappe.model.sync(doc);
						frm.refresh_fields();
						frm.dirty();
					});
			});
		} else if (grid.custom_buttons[label]) grid.custom_buttons[label].toggleClass("hidden", !shown);
	},
});
