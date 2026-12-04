// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stock Count list (SKL-027): columns number, date, warehouse, surplus, shortage, status; filters warehouse,
// status, period, «Лише мої»; the status is calculated on the server (count_status).
const STOCK_COUNT_LIST = "beeone_app.inventory.doctype.stock_count.stock_count_list";

frappe.listview_settings["Stock Count"] = {
	add_fields: ["posting_date", "posting_time", "warehouse", "surplus_amount", "shortage_amount", "responsible", "docstatus"],
	order_by: "posting_date desc, posting_time desc, name desc",
	statuses: {},

	onload(listview) {
		const settings = frappe.listview_settings["Stock Count"];
		frappe.call({
			method: `${STOCK_COUNT_LIST}.get_list_settings`,
			callback(r) {
				settings.statuses = (r.message && r.message.status_labels) || {};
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
					listview.filter_area.add([["Stock Count", "posting_date", "between", [value[0], value[1]]]]);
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
						listview.filter_area.add([["Stock Count", "responsible", "=", employee || "-"]]);
					});
				}
			},
		});
	},

	// the status is calculated server-side: the list asks for it per document
	get_indicator(doc) {
		if (doc.docstatus !== 1) return [__("Не проведено"), "gray", "docstatus,!=,1"];
		const key = doc.status;
		if (key === "processed") return [__("Оформлено"), "green", "docstatus,=,1"];
		return [__("Проведено, не оформлено"), "yellow", "docstatus,=,1"];
	},

	refresh(listview) {
		const names = (listview.data || []).filter((d) => d.docstatus === 1 && !d.status).map((d) => d.name);
		if (!names.length) return;
		frappe.call({
			method: `${STOCK_COUNT_LIST}.get_list_data`,
			args: { limit: 0 },
			callback(r) {
				const by = {};
				((r.message && r.message.data) || []).forEach((d) => (by[d.name] = d.status));
				let changed = false;
				listview.data.forEach((d) => {
					if (by[d.name] && d.status !== by[d.name]) {
						d.status = by[d.name];
						changed = true;
					}
				});
				if (changed) listview.render();
			},
		});
	},

	formatters: {
		surplus_amount(value) {
			return format_currency(value || 0);
		},
		shortage_amount(value) {
			return format_currency(value || 0);
		},
	},
};
