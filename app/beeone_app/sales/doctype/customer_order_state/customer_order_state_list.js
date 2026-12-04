// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Customer Order State list (PRD-153): title with colour, group, for work orders, sort order;
// sorted by group (open, in_progress, completed, canceled) and then by sort_order.
frappe.provide("beeone_app.sales");

beeone_app.sales.ORDER_STATE_GROUPS = {
	open: __("Відкрите"),
	in_progress: __("В роботі"),
	completed: __("Завершене"),
	canceled: __("Скасоване"),
};

beeone_app.sales.order_state_group_rank = function (group) {
	const rank = Object.keys(beeone_app.sales.ORDER_STATE_GROUPS).indexOf(group);
	return rank < 0 ? 99 : rank;
};

// Filters of the state picker by order kind ("sale" never sees work-order states).
beeone_app.sales.order_state_filters = function (order_kind) {
	const filters = { deletion_mark: 0 };
	if (order_kind !== "work_order") filters.for_work_orders = 0;
	return filters;
};

frappe.listview_settings["Customer Order State"] = {
	add_fields: ["title", "color", "state_group", "sort_order", "for_work_orders", "deletion_mark"],
	hide_name_column: true,
	// the group order is not alphabetical, so rows are ordered by the group rank on the client
	order_by: "sort_order asc",

	onload(listview) {
		listview.filter_area && listview.filter_area.add([["Customer Order State", "deletion_mark", "=", 0]]);
	},

	prepare_data(data) {
		data.sort(
			(a, b) =>
				beeone_app.sales.order_state_group_rank(a.state_group) -
					beeone_app.sales.order_state_group_rank(b.state_group) ||
				(a.sort_order || 0) - (b.sort_order || 0)
		);
	},

	formatters: {
		title(value, df, doc) {
			const text = frappe.utils.escape_html(value || "");
			const color = frappe.utils.escape_html((doc && doc.color) || "");
			const dot = color ? `<span style="color:${color}">&#9679;</span> ` : "";
			return doc && doc.deletion_mark ? `${dot}<s>${text}</s>` : dot + text;
		},
		state_group(value) {
			return beeone_app.sales.ORDER_STATE_GROUPS[value] || value || "";
		},
	},

	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};
