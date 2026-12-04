// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Cash Receipt list (GRO-118): columns date, number, operation kind, organization, cash box, counterparty, amount,
// currency, comment; filters period, organization, cash box, operation kind, counterparty; sorted by date descending;
// a not posted document is grey. The organization column is hidden while there is a single organization.
frappe.listview_settings["Cash Receipt"] = {
	add_fields: [
		"posting_date",
		"posting_time",
		"operation_kind",
		"organization",
		"cash_box",
		"counterparty",
		"document_amount",
		"currency",
		"comment",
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
					listview.filter_area.add([["Cash Receipt", "posting_date", "between", [value[0], value[1]]]]);
				}
			},
		});

		// the filters organization, cash box, operation kind and counterparty are standard filters of the fields
		frappe.db.count("Organization").then((count) => {
			if (count > 1) return;
			listview.columns = (listview.columns || []).filter((c) => c.df?.fieldname !== "organization");
			listview.settings.hf_single_organization = true;
			listview.refresh();
		});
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
