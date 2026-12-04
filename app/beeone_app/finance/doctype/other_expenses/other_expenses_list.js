// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Other Expenses list (FIN-414): columns date, number, counterparty, amount, VAT; filters period and counterparty;
// sorted by date descending; colour by state (draft / posted / marked for deletion).
frappe.listview_settings["Other Expenses"] = {
	add_fields: ["posting_date", "posting_time", "counterparty", "document_amount", "vat_total", "docstatus", "deletion_mark"],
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
					listview.filter_area.add([["Other Expenses", "posting_date", "between", [value[0], value[1]]]]);
				}
			},
		});
		listview.page.add_field({
			fieldname: "counterparty",
			fieldtype: "Link",
			options: "Counterparty",
			label: __("Counterparty"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("counterparty");
				if (value) listview.filter_area.add([["Other Expenses", "counterparty", "=", value]]);
			},
		});
	},

	get_indicator(doc) {
		if (doc.deletion_mark) return [__("Marked for deletion"), "red", "deletion_mark,=,1"];
		if (doc.docstatus === 1) return [__("Posted"), "green", "docstatus,=,1"];
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		return [__("Not posted"), "orange", "docstatus,=,0"];
	},

	formatters: {
		document_amount(value) {
			return format_currency(value || 0);
		},
		vat_total(value) {
			return format_currency(value || 0);
		},
	},
};
