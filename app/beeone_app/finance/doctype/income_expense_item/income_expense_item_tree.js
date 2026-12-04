// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.treeview_settings["Income Expense Item"] = {
	breadcrumb: "Finance",
	title: __("Income and Expense Items"),
	root_label: __("Income and Expense Items"),
	get_tree_root: false,
	// Відбір за типом статті.
	filters: [
		{
			fieldname: "item_kind",
			fieldtype: "Select",
			options: "\nincome\nexpense",
			label: __("Item Kind"),
		},
	],
	fields: [
		{ fieldname: "title", fieldtype: "Data", label: __("Title"), reqd: 1 },
		{ fieldname: "is_group", fieldtype: "Check", label: __("Is Group") },
	],
	ignore_fields: ["parent_item"],
	// Колонки: найменування, тип, вид, спосіб розподілу.
	extend_toolbar: true,
	get_label(node) {
		const d = node.data || {};
		const parts = [d.title || node.label];
		if (d.item_kind) parts.push(__(d.item_kind));
		if (d.expense_class) parts.push(__(d.expense_class));
		if (d.distribution_method && d.distribution_method !== "none") parts.push(__(d.distribution_method));
		return parts.join(" · ");
	},
	onload(treeview) {
		const kind = () => (treeview.page.fields_dict.item_kind || {}).get_value?.() || "";
		treeview.page.add_inner_button(__("Create Group"), () => {
			const values = { is_group: 1 };
			if (kind()) values.item_kind = kind();
			const node = treeview.tree && treeview.tree.get_selected_node && treeview.tree.get_selected_node();
			if (node && node.data && node.data.value && node.is_root !== true) {
				values.parent_item = node.data.value;
			}
			frappe.new_doc("Income Expense Item", values);
		});
	},
	toolbar: [
		{
			label: __("Create Group"),
			condition: (node) => node.expandable,
			click(node) {
				frappe.new_doc("Income Expense Item", { is_group: 1, parent_item: node.data.value });
			},
		},
	],
};
