// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// T-2834: Inventory Writedown form — the command «Заповнити партіями» (the ledger batches in stock on the date).
// Source: docs/склад/уцінка-запасів.md (Заповнення).
frappe.ui.form.on("Inventory Writedown", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.add_custom_button(__("Заповнити партіями"), () => {
			frappe.prompt(
				[{ fieldname: "item", fieldtype: "Link", options: "Item", label: __("Item"), description: __("Порожньо — уся номенклатура із залишком") }],
				(values) => frm.call({ doc: frm.doc, method: "fill_batches", args: { item: values.item || null }, freeze: true })
					.then(() => { frm.refresh_fields(); frm.dirty(); }),
				__("Заповнити партіями"),
			);
		});
	},
});

frappe.ui.form.on("Inventory Writedown Item", {
	net_realizable_value(frm) {
		frm.dirty();
	},
});
