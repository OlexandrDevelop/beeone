// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-217: Provision Settings list — organization, method, vacation reserve and warranty provision flags.
// Source: docs/бухоблік/налаштування-резервів.md (Форми).
frappe.listview_settings["Provision Settings"] = {
	add_fields: ["organization", "doubtful_method", "vacation_reserve", "warranty_provision", "deletion_mark"],
	hide_name_column: true,
	order_by: "organization asc",
};
