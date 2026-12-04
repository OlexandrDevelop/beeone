// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stock Transfer list (SKL-052): columns number, date, kind, sender, receiver, responsible, comment;
// filters warehouse (sender or receiver), kind, period, «Лише мої». For to_department the receiver is the department.
frappe.listview_settings["Stock Transfer"] = {
	add_fields: [
		"posting_date", "posting_time", "operation_kind", "warehouse_from", "warehouse_to", "department",
		"responsible", "comment", "docstatus",
	],
	order_by: "posting_date desc, posting_time desc, name desc",

	onload(listview) {
		listview.page.add_field({
			fieldname: "warehouse",
			fieldtype: "Link",
			options: "Business Unit",
			label: __("Склад"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("warehouse_from");
				listview.filter_area.remove("warehouse_to");
				listview.warehouse_either = value || null;
				listview.refresh();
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
					listview.filter_area.add([["Stock Transfer", "posting_date", "between", [value[0], value[1]]]]);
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
						listview.filter_area.add([["Stock Transfer", "responsible", "=", employee || "-"]]);
					});
				}
			},
		});
	},

	// the warehouse filter matches either side: it is applied as an OR over the sender and the receiver
	refresh(listview) {
		if (!listview.warehouse_either || listview.warehouse_either_applied === listview.warehouse_either) return;
		listview.warehouse_either_applied = listview.warehouse_either;
		frappe.call({
			method: "beeone_app.inventory.doctype.stock_transfer.stock_transfer_list.get_list_data",
			args: { warehouse: listview.warehouse_either },
			callback(r) {
				const names = ((r.message && r.message.data) || []).map((d) => d.name);
				listview.filter_area.remove("name");
				listview.filter_area.add([["Stock Transfer", "name", "in", names.length ? names : ["-"]]]);
			},
		});
	},

	formatters: {
		warehouse_to(value, df, doc) {
			// to_department: the department instead of the receiving warehouse
			const shown = doc && doc.operation_kind === "to_department" ? doc.department : value;
			return frappe.utils.escape_html(shown || "");
		},
	},
};

// Document form: tabs «Товари» (Додати, Підбір, Сканер, Серійні номери) and «Додатково»; totals under the table
frappe.ui.form.on("Stock Transfer", {
	refresh(frm) {
		frm.trigger("render_totals");
	},
	operation_kind(frm) {
		frm.trigger("render_totals");
	},
	inventory_add(frm) {
		frm.trigger("render_totals");
	},
	render_totals(frm) {
		const rows = frm.doc.inventory || [];
		const base = rows.reduce((s, r) => s + (r.qty || 0) * (r.conversion_factor || 1), 0);
		let text = `${__("Рядків")}: ${rows.length}; ${__("Кількість (базова)")}: ${flt(base, 3)}`;
		if (frm.doc.operation_kind === "to_retail") {
			text += `; ${__("Роздрібна сума")}: ${format_currency(frm.doc.retail_total || 0)}`;
		}
		frm.set_df_property("inventory", "description", text);
	},
});

frappe.ui.form.on("Stock Transfer Item", {
	qty(frm) {
		frm.trigger("render_totals");
	},
	conversion_factor(frm) {
		frm.trigger("render_totals");
	},
	inventory_remove(frm) {
		frm.trigger("render_totals");
	},
});
