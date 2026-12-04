// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-265: Dividend Accrual list — date, number, decision, total.
// Source: docs/бухоблік/нарахування-дивідендів.md (Форми).
frappe.listview_settings["Dividend Accrual"] = {
	add_fields: ["posting_date", "decision", "total_amount", "docstatus"],
	hide_name_column: false,
	order_by: "posting_date desc, posting_time desc",
};
