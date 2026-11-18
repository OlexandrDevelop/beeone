// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Skeleton: the page takes the initial state from the server and shows the register and the shift.
// Scanning, basket, payment and commands are ROZ-300…ROZ-307.
frappe.pages["pos-workplace"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Робоче місце касира"),
		single_column: true,
	});
	const body = $('<div class="pos-workplace"></div>').appendTo($(page.body));
	const method = "hivefirm.retail.page.pos_workplace.pos_workplace.get_state";

	function refresh(pos_register) {
		frappe.call(method, { pos_register: pos_register }).then((r) => {
			const state = r.message || {};
			body.empty();
			body.attr("data-pos-register", state.pos_register || "");
			body.attr("data-shift", state.shift || "");
			body.attr("data-shift-state", state.shift_state || "");
		});
	}

	const field = page.add_field({
		fieldname: "pos_register",
		label: __("Каса РРО"),
		fieldtype: "Link",
		options: "POS Register",
		reqd: 1,
		change: () => refresh(field.get_value()),
	});
	const wanted = (frappe.route_options || {}).pos_register;
	frappe.route_options = null;
	frappe.call(method, { pos_register: wanted }).then((r) => {
		const state = r.message || {};
		if (state.pos_register) field.set_value(state.pos_register);
		else refresh();
	});
};
