// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stock Reservation list (SKL-058): columns number, date, warehouse, rows count, responsible;
// filters warehouse, period, «Лише мої».
const STOCK_RESERVATION_LIST = "beeone_app.inventory.doctype.stock_reservation.stock_reservation_list";

frappe.listview_settings["Stock Reservation"] = {
	add_fields: ["posting_date", "posting_time", "warehouse", "responsible", "docstatus"],
	order_by: "posting_date desc, posting_time desc, name desc",

	onload(listview) {
		listview.page.add_field({
			fieldname: "warehouse",
			fieldtype: "Link",
			options: "Warehouse",
			label: __("Warehouse"),
			change() {
				listview.filter_area.remove("warehouse");
				const value = this.get_value();
				if (value) listview.filter_area.add([["Stock Reservation", "warehouse", "=", value]]);
			},
		});
		listview.page.add_field({
			fieldname: "period",
			fieldtype: "DateRange",
			label: __("Period"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("posting_date");
				if (value && value[0] && value[1]) {
					listview.filter_area.add([["Stock Reservation", "posting_date", "between", [value[0], value[1]]]]);
				}
			},
		});
		listview.page.add_field({
			fieldname: "only_mine",
			fieldtype: "Check",
			label: __("Лише мої"),
			change() {
				listview.filter_area.remove("responsible");
				if (this.get_value()) {
					frappe.db.get_value("Employee", { user: frappe.session.user }, "name").then((r) => {
						const employee = r.message && r.message.name;
						listview.filter_area.add([["Stock Reservation", "responsible", "=", employee || "-"]]);
					});
				}
			},
		});
	},

	// the number of rows is computed on the server for the visible documents
	refresh(listview) {
		frappe.call({
			method: `${STOCK_RESERVATION_LIST}.get_list_data`,
			args: { limit: 0 },
			callback(r) {
				const by = {};
				((r.message && r.message.data) || []).forEach((d) => (by[d.name] = d.rows_count));
				(listview.data || []).forEach((d) => (d.rows_count = by[d.name] || 0));
				listview.render();
			},
		});
	},

	formatters: {
		rows_count(value) {
			return value || 0;
		},
	},
};
