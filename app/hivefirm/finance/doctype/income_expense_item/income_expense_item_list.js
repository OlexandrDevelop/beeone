// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.listview_settings["Income Expense Item"] = {
	add_fields: ["title", "item_kind", "expense_class", "distribution_method", "is_group", "deletion_mark"],
	hide_name_column: true,
	order_by: "code asc",
	// Ієрархічний список: за замовчуванням відкривається дерево.
	hide_name_filter: true,

	onload(listview) {
		// Позначені на видалення не показуються, доки їх не запитано.
		if (!listview.filter_area.get().some((f) => f[1] === "deletion_mark")) {
			listview.filter_area.add([["Income Expense Item", "deletion_mark", "=", 0]]);
		}
		listview.page.add_inner_button(__("Tree"), () => frappe.set_route("Tree", "Income Expense Item"));
		listview.page.add_inner_button(__("Create Group"), () => {
			const kind = (listview.filter_area.get().find((f) => f[1] === "item_kind") || [])[3];
			const values = { is_group: 1 };
			if (kind) values.item_kind = kind;
			frappe.new_doc("Income Expense Item", values);
		});
	},
};
