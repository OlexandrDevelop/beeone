// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.listview_settings["Counterparty Segment"] = {
	add_fields: ["segment_name", "segment_kind", "members_count", "last_refresh", "author", "deletion_mark"],
	hide_name_column: true,
	order_by: "segment_name asc",

	// Відбори «Вид» і «Автор»; позначені на видалення приховані.
	onload(listview) {
		listview.filter_area.add([
			["Counterparty Segment", "deletion_mark", "=", 0],
		]);
	},

	// Форма вибору: «Найменування», «Кількість контрагентів»; пошук за найменуванням.
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};
