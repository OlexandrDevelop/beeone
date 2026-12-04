// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма списку: ПІБ, Контрагент, Посада, Роль, Телефон, E-mail, Основна; сортування за ПІБ.
// Відбори — Контрагент, Роль, «Лише основні». На вкладці контрагента список відкривається
// з відбором за контрагентом, колонка «Контрагент» прихована.
frappe.listview_settings["Contact Person"] = {
	add_fields: [
		"contact_name",
		"counterparty",
		"position",
		"contact_role",
		"main_phone",
		"main_email",
		"is_main",
		"deletion_mark",
	],
	hide_name_column: true,
	order_by: "contact_name asc",

	// Позначені на видалення приховані.
	filters: [["deletion_mark", "=", 0]],

	onload(listview) {
		const embedded = !!(frappe.route_options && frappe.route_options.counterparty);
		listview.hivefirm_embedded = embedded;
		listview.page.add_inner_button?.(__("Only Main"), () => {
			listview.filter_area.add([[listview.doctype, "is_main", "=", 1]]);
		});
		if (embedded) {
			listview.columns = (listview.columns || []).filter(
				(c) => !c.df || c.df.fieldname !== "counterparty"
			);
		}
	},

	// Форма вибору: ПІБ, Посада, Телефон; відбір за контрагентом документа.
	get_form_link_filters(doc) {
		const filters = { deletion_mark: 0 };
		if (doc && doc.counterparty) {
			filters.counterparty = doc.counterparty;
		}
		return filters;
	},
};
