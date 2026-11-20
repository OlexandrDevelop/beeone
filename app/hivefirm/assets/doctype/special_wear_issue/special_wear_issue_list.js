// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Special Wear Issue list (MAI-068): date, number, warehouse, holder (employee or department), write-off method, amount;
// filters — period, organization, warehouse, holder; sorted by date descending; colour by state.
// The amount is the sum of the line costs; it is read once for the loaded rows and cached on them.
frappe.listview_settings["Special Wear Issue"] = {
	add_fields: [
		"posting_date",
		"posting_time",
		"organization",
		"warehouse",
		"recipient_type",
		"employee",
		"department",
		"writeoff_method",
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
					listview.filter_area.add([["Special Wear Issue", "posting_date", "between", [value[0], value[1]]]]);
				}
			},
		});
	},

	get_indicator(doc) {
		if (doc.deletion_mark) return [__("Marked for deletion"), "red", "deletion_mark,=,1"];
		if (doc.docstatus === 1) return [__("Posted"), "green", "docstatus,=,1"];
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		return [__("Draft"), "orange", "docstatus,=,0"];
	},

	formatters: {
		employee(value, df, doc) {
			const holder = doc && doc.recipient_type === "department" ? doc.department : value;
			return frappe.utils.escape_html(holder || "");
		},
		__amount(value, df, doc) {
			return format_currency(doc && doc.__amount ? doc.__amount : 0);
		},
	},

	refresh(listview) {
		const rows = (listview.data || []).filter((d) => d.__amount === undefined);
		if (!rows.length) return;
		frappe
			.call({
				method: "frappe.client.get_list",
				args: {
					doctype: "Special Wear Issue Item",
					parent: "Special Wear Issue",
					fields: ["parent", "cost"],
					filters: [["parent", "in", rows.map((d) => d.name)]],
					limit_page_length: 0,
				},
			})
			.then((r) => {
				const sums = {};
				(r.message || []).forEach((line) => {
					sums[line.parent] = (sums[line.parent] || 0) + (line.cost || 0);
				});
				rows.forEach((d) => {
					d.__amount = sums[d.name] || 0;
				});
				listview.render_list();
			});
	},
};
