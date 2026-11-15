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
		for (const [label, fields] of Object.entries(groups)) {
			fields.forEach((fieldname) => {
				const field = frm.get_field(fieldname);
				if (field && field.df) {
					field.df.description = field.df.description || label;
				}
			});
		}
	},
});
