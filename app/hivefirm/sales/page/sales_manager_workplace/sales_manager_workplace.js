// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Skeleton: parameters of the page and an empty list.
// Behaviour of the parameters is PRD-185, the list and totals PRD-186, the commands PRD-187.
frappe.pages["sales-manager-workplace"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Робоче місце менеджера"),
		single_column: true,
	});
	const body = $('<div class="sales-manager-workplace"></div>').appendTo($(page.body));
	const state = { filters: {} };
	const method = "hivefirm.sales.page.sales_manager_workplace.sales_manager_workplace.";

	function refresh() {
		frappe.call(method + "get_workplace", { filters: state.filters }).then((r) => {
			body.empty();
			const data = r.message || { orders: [], totals: {} };
			body.attr("data-orders", data.orders.length);
		});
	}

	frappe.call(method + "get_filters").then((r) => {
		(r.message || []).forEach((p) => {
			const field = page.add_field({
				fieldname: p.fieldname,
				fieldtype: p.fieldtype,
				options: p.options,
				label: __(p.label),
				reqd: p.reqd,
				change: () => {
					state.filters[p.fieldname] = field.get_value();
					refresh();
				},
			});
		});
		page.set_primary_action(__("Оновити"), refresh);
		refresh();
	});
	wrapper.sales_manager_workplace = { state, refresh };
};
