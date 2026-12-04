// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Bank Receipt list (GRO-153): columns date, number, operation kind, bank account, counterparty, amount, currency,
// recognition status (state of the linked statement line); filters period, bank account, operation kind,
// counterparty, "created from statement" (statement_line is not empty); sorted by date descending.
frappe.listview_settings["Bank Receipt"] = {
	add_fields: [
		"posting_date",
		"posting_time",
		"operation_kind",
		"bank_account",
		"counterparty",
		"document_amount",
		"currency",
		"statement_line",
		"recognition_state",
		"docstatus",
		"deletion_mark",
	],
	order_by: "posting_date desc, posting_time desc, name desc",

	onload(listview) {
		listview.page.add_field({
			fieldname: "period",
			fieldtype: "DateRange",
			label: __("Period"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("posting_date");
				if (value && value[0] && value[1]) {
					listview.filter_area.add([["Bank Receipt", "posting_date", "between", [value[0], value[1]]]]);
				}
			},
		});

		listview.page.add_field({
			fieldname: "created_from_statement",
			fieldtype: "Check",
			label: __("Created from statement"),
			change() {
				listview.filter_area.remove("statement_line");
				if (this.get_value()) {
					listview.filter_area.add([["Bank Receipt", "statement_line", "is", "set"]]);
				}
			},
		});
		// bank account, operation kind and counterparty are standard filters of the fields
	},

	get_indicator(doc) {
		if (doc.deletion_mark) return [__("Marked for deletion"), "red", "deletion_mark,=,1"];
		if (doc.docstatus === 1) return [__("Posted"), "green", "docstatus,=,1"];
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		return [__("Not posted"), "gray", "docstatus,=,0"];
	},

	formatters: {
		document_amount(value) {
			return format_currency(value || 0);
		},
	},
};
