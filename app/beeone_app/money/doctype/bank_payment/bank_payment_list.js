// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Bank Payment list (GRO-174): columns date, number, operation kind, bank account, counterparty, amount, currency
// (in_list_view of the doctype); quick filters period, bank account and operation kind; indicator by the status.
frappe.listview_settings["Bank Payment"] = {
	add_fields: [
		"posting_date", "operation_kind", "bank_account", "counterparty", "document_amount", "currency", "docstatus",
	],
	// newest first: by date, then by time
	order_by: "posting_date desc, posting_time desc",

	get_indicator(doc) {
		const status = { 0: ["Не проведено", "light-gray"], 1: ["Проведено", "blue"], 2: ["Скасовано", "red"] }[doc.docstatus];
		return [__(status[0]), status[1], "docstatus,=," + doc.docstatus];
	},
};
