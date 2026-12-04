// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.listview_settings["Acquiring Terminal"] = {
	add_fields: [
		"title",
		"organization",
		"acquirer",
		"bank_account",
		"commission_percent",
		"terminal_id",
		"is_inactive",
		"deletion_mark",
	],
	columns: [
		"title",
		"organization",
		"acquirer",
		"bank_account",
		"commission_percent",
	],
	hide_name_column: true,
	order_by: "title asc",

	// Відбори: організація, «Не використовується» (is_inactive)
	filters: [
		["is_inactive", "=", 0],
	],

	get_indicator(doc) {
		if (doc.deletion_mark) {
			return [__("Deleted"), "red", "deletion_mark,=,1"];
		}
		if (doc.is_inactive) {
			return [__("Inactive"), "gray", "is_inactive,=,1"];
		}
	},

	formatters: {
		title(value, df, doc) {
			const text = frappe.utils.escape_html(value || "");
			return doc && doc.deletion_mark ? `<s>${text}</s>` : text;
		},
	},

	onload(listview) {
		if (!listview.filter_area.exists(["Acquiring Terminal", "is_inactive", "=", 1]) && !frappe.route_options) {
			if (!listview.filter_area.exists(["Acquiring Terminal", "is_inactive", "=", 0])) {
				listview.filter_area.add([["Acquiring Terminal", "is_inactive", "=", 0]]);
			}
		}
	},

	// Форма вибору: неактивні й позначені на видалення приховані
	get_form_link_filters() {
		return { is_inactive: 0, deletion_mark: 0 };
	},
};

frappe.provide("beeone_app.money");

// Пошук термінала для документів із відбором за точкою, організацією, рахунком
beeone_app.money.acquiring_terminal_query = function (filters) {
	return {
		query: "beeone_app.money.api.acquiring_terminal_query",
		filters: filters || {},
	};
};
