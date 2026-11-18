// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.ui.form.on("Income Expense Item", {
	refresh(frm) {
		const groups = {
			"Основне": ["title", "parent_item", "item_kind", "expense_class"],
			"Розподіл": ["distribution_method"],
			"Рахунок": ["management_account", "expense_element"],
		};
		frm.hivefirm_field_groups = groups;
		// «Розподіл» видимий лише для непрямих витрат; групи не мають типу, виду, рахунку.
		const indirect = frm.doc.expense_class === "indirect";
		frm.toggle_display("distribution_method", !frm.doc.is_group && indirect);
		["item_kind", "expense_class", "management_account", "expense_element"].forEach((f) =>
			frm.toggle_display(f, !frm.doc.is_group)
		);
		frm.toggle_display("expense_class", !frm.doc.is_group && frm.doc.item_kind === "expense");
		frm.toggle_display("distribution_method", !frm.doc.is_group && frm.doc.item_kind === "expense" && indirect);
		for (const [label, fields] of Object.entries(groups)) {
			fields.forEach((fieldname) => {
				const field = frm.get_field(fieldname);
				if (field && field.df) {
					field.df.description = field.df.description || label;
				}
			});
		}
	},
	expense_class(frm) {
		frm.trigger("refresh");
	},
	item_kind(frm) {
		frm.trigger("refresh");
	},
});
