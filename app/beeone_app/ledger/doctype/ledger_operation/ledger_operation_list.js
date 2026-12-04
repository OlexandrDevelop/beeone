// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

const LEDGER_OPERATION_LIST = "beeone_app.ledger.doctype.ledger_operation.ledger_operation_list";

// Columns: date, number, organization, content, amount, responsible.
frappe.listview_settings["Ledger Operation"] = {
	add_fields: ["posting_date", "organization", "operation_content", "document_amount", "responsible", "docstatus"],
	onload(listview) {
		listview.page.add_field({
			fieldname: "responsible",
			fieldtype: "Link",
			options: "Employee",
			label: __("Responsible"),
			change() {
				listview.filter_area.remove("responsible");
				if (this.get_value()) listview.filter_area.add([["Ledger Operation", "responsible", "=", this.get_value()]]);
			},
		});
		listview.page.add_field({
			fieldname: "period",
			fieldtype: "DateRange",
			label: __("Period"),
			change() {
				const value = this.get_value();
				frappe
					.call({
						method: `${LEDGER_OPERATION_LIST}.list_filters`,
						args: { date_from: value && value[0], date_to: value && value[1] },
					})
					.then((r) => {
						listview.filter_area.remove("posting_date");
						if (r.message && r.message.length) listview.filter_area.add(r.message);
					});
			},
		});
	},
	formatters: {
		document_amount(value) {
			return format_currency(value || 0);
		},
	},
};
