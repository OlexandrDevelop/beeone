// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Skeleton: tabs by sections, search on top, buttons at the bottom.
// Values, changes, saving, search and access are added by KOM-120…KOM-126.
frappe.pages["accounting-settings"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Налаштування обліку"),
		single_column: true,
	});
	const body = $(page.body);
	const search = $('<input type="text" class="form-control accounting-settings-search">')
		.attr("placeholder", __("Пошук за назвою опції"))
		.appendTo(body);
	const tabs = $('<div class="accounting-settings-tabs"></div>').appendTo(body);
	const footer = $('<div class="accounting-settings-buttons"></div>').appendTo(body);
	frappe
		.call("hivefirm.company.page.accounting_settings.accounting_settings.get_layout")
		.then((r) => {
			const layout = r.message;
			layout.sections.forEach((section) => {
				const tab = $('<div class="accounting-settings-section"></div>').appendTo(tabs);
				$("<h5>").text(__(section.label)).appendTo(tab);
				section.elements.forEach((el) => {
					$("<div class='accounting-settings-element'>")
						.attr("data-fieldname", el.fieldname)
						.attr("data-kind", el.kind)
						.text(__(el.label))
						.appendTo(tab);
				});
			});
			layout.buttons.forEach((label) => {
				$('<button class="btn btn-default btn-sm">').text(__(label)).appendTo(footer);
			});
		});
	wrapper.accounting_settings = { search, tabs, footer };
};
