// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stock Surplus list (SKL-035): columns number, date, kind, warehouse, amount, responsible;
// filters warehouse, kind, period, «Лише мої».
const STOCK_SURPLUS_LIST = "beeone_app.inventory.doctype.stock_surplus.stock_surplus_list";

frappe.listview_settings["Stock Surplus"] = {
	add_fields: ["posting_date", "posting_time", "operation_kind", "warehouse", "document_amount", "responsible", "docstatus"],
	order_by: "posting_date desc, posting_time desc, name desc",

	onload(listview) {
		listview.page.add_field({
			fieldname: "warehouse",
			fieldtype: "Link",
			options: "Business Unit",
			label: __("Склад"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("warehouse");
				if (value) listview.filter_area.add([["Stock Surplus", "warehouse", "=", value]]);
			},
		});
		listview.page.add_field({
			fieldname: "operation_kind",
			fieldtype: "Select",
			options: "\nsurplus\nother",
			label: __("Вид операції"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("operation_kind");
				if (value) listview.filter_area.add([["Stock Surplus", "operation_kind", "=", value]]);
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
					listview.filter_area.add([["Stock Surplus", "posting_date", "between", [value[0], value[1]]]]);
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
						listview.filter_area.add([["Stock Surplus", "responsible", "=", employee || "-"]]);
					});
				}
			},
		});
	},

	formatters: {
		document_amount(value) {
			return format_currency(value || 0);
		},
	},
};

// Document form: tab «Товари» commands, «Додатково» (stock_count, comment); «Створити на підставі › Прибутковий ордер»
frappe.ui.form.on("Stock Surplus", {
	refresh(frm) {
		frm.trigger("add_items_commands");
		frm.trigger("add_receipt_order_button");
	},

	add_items_commands(frm) {
		if (frm.doc.docstatus !== 0) return;
		const grid = frm.fields_dict.inventory && frm.fields_dict.inventory.grid;
		if (!grid || grid.__surplus_commands) return;
		grid.__surplus_commands = true;
		grid.add_custom_button(__("Підбір"), () => frm.trigger("pick_items"));
		grid.add_custom_button(__("Сканер"), () => frm.trigger("scan_barcode"));
		grid.add_custom_button(__("Серійні номери"), () => {
			const tab = frm.fields_dict.serial_numbers;
			if (tab && tab.wrapper) tab.wrapper.scrollIntoView();
		});
		grid.add_custom_button(__("Заповнити за інвентаризацією"), () => frm.trigger("fill_by_stock_count"));
	},

	// only for a posted document of an order warehouse (use_order_scheme)
	async add_receipt_order_button(frm) {
		if (frm.doc.docstatus !== 1 || !frm.doc.warehouse) return;
		const r = await frappe.call({
			method: `${STOCK_SURPLUS_LIST}.get_form_meta`,
			args: { doc: frm.doc },
		});
		const available = ((r.message && r.message.create_based_on) || []).length > 0;
		if (!available) return;
		frm.add_custom_button(
			__("Прибутковий ордер"),
			() => {
				frappe.new_doc("Warehouse Receipt Order", {
					basis_doctype: "Stock Surplus",
					basis_document: frm.doc.name,
				});
			},
			__("Створити на підставі")
		);
	},
});
