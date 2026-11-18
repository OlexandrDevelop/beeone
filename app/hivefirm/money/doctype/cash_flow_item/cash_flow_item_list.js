// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Cash Flow Item list (GRO-263): hierarchical (tree), columns title, direction («Вид руху»), cash_flow_activity;
// filter by direction; quick search by title; elements marked for deletion are struck through.
frappe.listview_settings["Cash Flow Item"] = {
	add_fields: ["title", "direction", "cash_flow_activity", "is_group", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",
	filters: [],

	formatters: {
		title(value, df, doc) {
			const text = frappe.utils.escape_html(value || "");
			return doc && doc.deletion_mark ? `<s>${text}</s>` : text;
		},
		direction(value) {
			return frappe.utils.escape_html(
				value === "receipt" ? __("Receipt") : value === "payment" ? __("Payment") : __("Any")
			);
		},
	},

	// Hierarchical form of the list is the tree.
	onload(listview) {
		listview.page.add_inner_button(__("Tree"), () => frappe.set_route("Tree", "Cash Flow Item"));
	},
};

frappe.provide("hivefirm.money");

// Picker filters by document direction: receipt -> receipt, payment -> payment; transfer, opening balances
// have no direction filter (GRO-263 cash_flow_item_query).
hivefirm.money.cash_flow_item_query = function (direction) {
	const filters = {};
	if (direction === "receipt" || direction === "payment") filters.direction = direction;
	return { query: "hivefirm.money.api.cash_flow_item_query", filters };
};
