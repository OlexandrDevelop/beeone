// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма списку: Найменування, Періодичність, Основний, Діючий; сортування за найменуванням.
// Індикатор: «Основний» (зелений), «Недіючий» (сірий).
// Форма вибору: Найменування, Періодичність; лише діючі й не позначені на видалення.
frappe.listview_settings["Planning Scenario"] = {
	add_fields: ["title", "periodicity", "is_default", "is_active", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",

	get_indicator(doc) {
		if (!doc.is_active) {
			return [__("Inactive"), "gray", "is_active,=,0"];
		}
		if (doc.is_default) {
			return [__("Default"), "green", "is_default,=,1"];
		}
	},

	get_form_link_filters() {
		return { is_active: 1, deletion_mark: 0 };
	},
};
