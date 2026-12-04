// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Organization list (KOM-068): columns, «Код ЄДРПОУ / РНОКПП», marked ones hidden by default, picker filters.
frappe.listview_settings["Organization"] = {
	add_fields: ["title", "legal_entity_kind", "edrpou", "rnokpp", "vat_number", "main_bank_account", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",

	onload(listview) {
		// «Показувати позначені на видалення» is off by default: deletion_mark = 0
		if (!listview.filter_area.exists(["Organization", "deletion_mark", "=", 1]) && !frappe.route_options) {
			listview.filter_area.add([["Organization", "deletion_mark", "=", 0]]);
		}
	},

	// calculated column «Код ЄДРПОУ / РНОКПП»
	formatters: {
		edrpou(value, df, doc) {
			const code = doc.legal_entity_kind === "individual_entrepreneur" ? doc.rnokpp : doc.edrpou;
			return frappe.utils.escape_html(code || "");
		},
	},

	// Picker: organizations not marked for deletion
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};
