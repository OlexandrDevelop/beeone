// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-120: Ledger Period Closing list — columns, filters by organization and year, colour by state.
// Source: docs/бухоблік/закриття-періоду.md (Форми).
const CLOSING_LIST_STATE_COLORS = { done: "green", warning: "orange", error: "red", pending: "gray", skipped: "gray" };

const CLOSING_LIST_STATE_LABELS = {
	done: __("Виконано"),
	warning: __("Виконано з попередженнями"),
	error: __("Помилка"),
	pending: __("Не виконано"),
	skipped: __("Не потрібен"),
};

frappe.listview_settings["Ledger Period Closing"] = {
	add_fields: ["period", "organization", "closing_state", "responsible"],
	hide_name_column: false,
	order_by: "period desc",
	get_indicator(doc) {
		const state = doc.closing_state;
		if (!state) return null;
		return [
			CLOSING_LIST_STATE_LABELS[state] || state,
			CLOSING_LIST_STATE_COLORS[state] || "gray",
			`closing_state,=,${state}`,
		];
	},
	onload(listview) {
		// the filter by year of the month
		listview.page.add_field(
			{
				fieldname: "year",
				label: __("Рік"),
				fieldtype: "Int",
				onchange() {
					const year = cint(this.get_value());
					listview.filter_area.remove("period");
					if (year) {
						listview.filter_area.add([["Ledger Period Closing", "period", "between", [`${year}-01-01`, `${year}-12-31`]]]);
					}
				},
			},
			".standard-filter-section"
		);
	},
};
