// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Cash Flow Item tree (GRO-263): groups and items, filter by direction («Вид руху»), quick search by title.
frappe.treeview_settings["Cash Flow Item"] = {
	breadcrumb: "Money",
	title: __("Cash Flow Items"),
	root_label: __("Cash Flow Items"),
	get_tree_root: false,
	filters: [
		{
			fieldname: "direction",
			fieldtype: "Select",
			options: [
				{ value: "", label: __("Any") },
				{ value: "receipt", label: __("Receipt") },
				{ value: "payment", label: __("Payment") },
			],
			label: __("Direction"),
		},
	],
	fields: [
		{ fieldname: "title", fieldtype: "Data", label: __("Title"), reqd: 1 },
		{ fieldname: "is_group", fieldtype: "Check", label: __("Is Group") },
		{ fieldname: "direction", fieldtype: "Select", options: "\nreceipt\npayment", label: __("Direction") },
		{
			fieldname: "cash_flow_activity",
			fieldtype: "Select",
			options: "operating\ninvesting\nfinancing",
			label: __("Cash Flow Activity"),
		},
		{ fieldname: "comment", fieldtype: "Text", label: __("Comment") },
	],
	ignore_fields: ["parent_item"],
	extend_toolbar: true,
	get_label(node) {
		const d = node.data || {};
		const parts = [d.title || node.label];
		if (d.direction) parts.push(d.direction === "receipt" ? __("Receipt") : __("Payment"));
		if (d.cash_flow_activity) parts.push(__(d.cash_flow_activity));
		return parts.join(" · ");
	},
};
