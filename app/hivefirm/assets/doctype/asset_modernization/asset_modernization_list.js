// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Asset Modernization list (MAI-078): posting date, number, asset, amount; filters — organization, asset.
frappe.listview_settings["Asset Modernization"] = {
	add_fields: ["posting_date", "asset", "amount", "organization", "docstatus"],
	onload(listview) {
		["organization", "asset"].forEach((fieldname) => {
			const field = frappe.meta.get_docfield("Asset Modernization", fieldname);
			if (field) field.in_standard_filter = 1;
		});
	},
};
