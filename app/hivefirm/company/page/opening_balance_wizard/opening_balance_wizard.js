// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Skeleton: one block per step of the wizard.
// Data entry, checks and creation of documents are added by the following tasks.
frappe.pages["opening-balance-wizard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Помічник введення початкових залишків"),
		single_column: true,
	});
	const steps = $('<div class="opening-balance-wizard-steps"></div>').appendTo($(page.body));
	frappe
		.call("hivefirm.company.page.opening_balance_wizard.opening_balance_wizard.get_layout")
		.then((r) => {
			r.message.steps.forEach((step) => {
				$("<div class='opening-balance-wizard-step'>")
					.attr("data-fieldname", step.fieldname)
					.text(__(step.label))
					.appendTo(steps);
			});
		});
	wrapper.opening_balance_wizard = { steps };
};
