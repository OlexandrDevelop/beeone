// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// POS Receipt list (ROZ-090): date, number, register, cashier, amount, status, fiscal code;
// filters by shift, register and status; quick filters «Очікує відправки» and «Помилка».
// Row-level access (a cashier sees only the receipts of their registers) is server-side (permission_query_conditions).
const RECEIPT_COLORS = {
	fiscalized: "green",
	offline_pending: "orange",
	fiscal_error: "red",
	cancelled: "gray",
	draft: "gray",
	awaiting_payment: "blue",
	returned: "purple",
};

frappe.listview_settings["POS Receipt"] = {
	add_fields: [
		"posting_date", "pos_register", "cashier", "document_amount", "receipt_status", "fiscal_code", "shift",
	],
	order_by: "posting_date desc, posting_time desc",

	get_indicator(doc) {
		const color = RECEIPT_COLORS[doc.receipt_status] || "gray";
		return [__(frappe.utils.to_title_case((doc.receipt_status || "").replace(/_/g, " "))), color, `receipt_status,=,${doc.receipt_status}`];
	},

	onload(listview) {
		listview.page.add_inner_button(__("Awaiting Dispatch"), () => {
			listview.filter_area.clear().then(() => listview.filter_area.add([["POS Receipt", "receipt_status", "=", "offline_pending"]]));
		}, __("Quick Filters"));
		listview.page.add_inner_button(__("Error"), () => {
			listview.filter_area.clear().then(() => listview.filter_area.add([["POS Receipt", "receipt_status", "=", "fiscal_error"]]));
		}, __("Quick Filters"));
		// standard filter fields: shift, register, status
		["shift", "pos_register", "receipt_status"].forEach((f) => {
			const field = frappe.meta.get_docfield("POS Receipt", f);
			if (field) field.in_standard_filter = 1;
		});
	},
};
