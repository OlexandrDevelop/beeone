// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Cash Payment list (GRO-136): columns date, number, kind, organization, cash box, counterparty/employee, amount;
// filters by period, cash box, kind, counterparty; an unposted document is gray.
frappe.listview_settings["Cash Payment"] = {
	add_fields: ["posting_date", "operation_kind", "organization", "cash_box", "counterparty", "advance_holder", "document_amount", "docstatus"],
	hide_name_column: false,
	order_by: "posting_date desc, posting_time desc, name desc",

	get_indicator(doc) {
		return doc.docstatus === 1
			? [__("Проведений"), "green", "docstatus,=,1"]
			: [__("Не проведений"), "gray", "docstatus,=,0"];
	},

	formatters: {
		operation_kind(value) {
			return frappe.utils.escape_html(value ? __(value) : "");
		},
	},
};
