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

	frappe
		.call("hivefirm.company.page.manager_dashboard.manager_dashboard.get_layout")
		.then((r) => {
			r.message.params.forEach((p) => {
				const field = page.add_field({
					fieldname: p.fieldname,
					fieldtype: p.fieldtype,
					options: p.options,
					label: __(p.label),
					default: p.default,
					change: () => {
						state.params[p.fieldname] = field.get_value();
						refresh();
					},
				});
			});
			page.set_primary_action(__("Оновити"), refresh);
			refresh();
		});
	wrapper.manager_dashboard = { state, refresh };
};
