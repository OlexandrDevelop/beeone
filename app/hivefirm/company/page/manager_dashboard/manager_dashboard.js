// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Skeleton: parameters, variants and one card per widget block.
// The widgets are added by KOM-178…KOM-180.
frappe.pages["manager-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Монітор керівника"),
		single_column: true,
	});
	const body = $('<div class="manager-dashboard"></div>').appendTo($(page.body));
	const state = { params: { period: "month", compare_previous: 1 } };

	function refresh() {
		body.empty();
		frappe
			.call("hivefirm.company.page.manager_dashboard.manager_dashboard.get_dashboard", {
				params: state.params,
			})
			.then((r) => {
				const widgets = (r.message && r.message.widgets) || [];
				widgets.forEach((w) => {
					$("<div class='manager-dashboard-widget'>")
						.attr("data-widget", w.id)
						.text(__(w.title))
						.appendTo(body);
				});
			});
	}

	const call = (method) => frappe.call(method).then((r) => r.message);
	Promise.all([
		call("hivefirm.company.page.manager_dashboard.manager_dashboard.get_layout"),
		call("hivefirm.company.dashboard.params.get_param_state"),
	]).then(([layout, ps]) => {
		Object.assign(state.params, ps.defaults);
		layout.params.forEach((p) => {
			if (!ps.visibility[p.fieldname]) {
				return;
			}
			const initial = ps.defaults[p.fieldname];
			const field = page.add_field({
				fieldname: p.fieldname,
				fieldtype: p.fieldtype,
				options: p.options,
				label: __(p.label),
				default: initial,
				get_query: ps.filters[p.fieldname] ? () => ({ filters: ps.filters[p.fieldname] }) : undefined,
				change: () => {
					state.params[p.fieldname] = field.get_value();
					refresh();
				},
			});
			if (initial !== undefined && initial !== null) {
				field.set_value(initial);
			}
		});
		page.set_primary_action(__("Оновити"), refresh);
		refresh();
	});
	wrapper.manager_dashboard = { state, refresh };
};
