// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-229: Provision Accrual list — date, number, kind, required amount, accrued; state colours.
// Source: docs/бухоблік/нарахування-резервів.md (Форми; Статуси).
frappe.listview_settings["Provision Accrual"] = {
	add_fields: ["posting_date", "operation_kind", "required_amount", "delta", "docstatus"],
	hide_name_column: false,
	order_by: "posting_date desc, posting_time desc",
	get_indicator(doc) {
		const states = { 0: ["Чернетка", "gray"], 1: ["Проведено", "green"], 2: ["Скасовано", "red"] };
		const [label, color] = states[doc.docstatus] || states[0];
		return [__(label), color, "docstatus,=," + doc.docstatus];
	},
};
