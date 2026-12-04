// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.pages["bank_exchange"].on_page_load = function (wrapper) {
	frappe.ui.make_app_page({ parent: wrapper, title: __("Bank Exchange"), single_column: true });
	frappe.call({
		method: "beeone_app.money.page.bank_exchange.bank_exchange.get_run_doctype",
		callback: (r) => frappe.new_doc(r.message),
	});
};
