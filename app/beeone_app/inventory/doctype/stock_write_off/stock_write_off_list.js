// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stock Write-off list (SKL-043): columns number, date, kind, warehouse, expense item, cost, responsible;
// filters warehouse, kind, expense item, period, «Лише мої».
const STOCK_WRITE_OFF_LIST = "beeone_app.inventory.doctype.stock_write_off.stock_write_off_list";

frappe.listview_settings["Stock Write-off"] = {
	add_fields: ["posting_date", "posting_time", "operation_kind", "warehouse", "expense_item", "total_cost", "responsible", "docstatus"],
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
				if (value) listview.filter_area.add([["Stock Write-off", "warehouse", "=", value]]);
			},
		});
		listview.page.add_field({
			fieldname: "operation_kind",
			fieldtype: "Select",
			options: "\nshortage\nspoilage\nto_expenses",
			label: __("Вид операції"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("operation_kind");
				if (value) listview.filter_area.add([["Stock Write-off", "operation_kind", "=", value]]);
			},
		});
		listview.page.add_field({
			fieldname: "expense_item",
			fieldtype: "Link",
			options: "Income Expense Item",
			label: __("Стаття витрат"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("expense_item");
				if (value) listview.filter_area.add([["Stock Write-off", "expense_item", "=", value]]);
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
					listview.filter_area.add([["Stock Write-off", "posting_date", "between", [value[0], value[1]]]]);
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
						listview.filter_area.add([["Stock Write-off", "responsible", "=", employee || "-"]]);
					});
				}
			},
		});
	},

	formatters: {
		total_cost(value, df, doc) {
			return doc && doc.docstatus === 1 ? format_currency(value || 0) : "";
		},
	},
};

// Document form: tab «Товари» commands, «Додатково» (stock_count, culprit, compensation_amount); «Створити на підставі › Видатковий ордер»
frappe.ui.form.on("Stock Write-off", {
	refresh(frm) {
		frm.trigger("add_items_commands");
		frm.trigger("add_issue_order_button");
	},

	add_items_commands(frm) {
		if (frm.doc.docstatus !== 0) return;
		const grid = frm.fields_dict.inventory && frm.fields_dict.inventory.grid;
		if (!grid || grid.__write_off_commands) return;
		grid.__write_off_commands = true;
		grid.add_custom_button(__("Додати"), () => grid.add_new_row());
		grid.add_custom_button(__("Підбір"), () => frm.trigger("pick_items"));
		grid.add_custom_button(__("Сканер"), () => frm.trigger("scan_barcode"));
		grid.add_custom_button(__("Серійні номери"), () => {
			const tab = frm.fields_dict.serial_numbers;
			if (tab && tab.wrapper) tab.wrapper.scrollIntoView();
		});
		grid.add_custom_button(__("Заповнити за інвентаризацією"), () => frm.trigger("fill_by_stock_count"));
	},

	// only for a posted document of an order warehouse (use_order_scheme)
	async add_issue_order_button(frm) {
		if (frm.doc.docstatus !== 1 || !frm.doc.warehouse) return;
		const r = await frappe.call({
			method: `${STOCK_WRITE_OFF_LIST}.get_form_meta`,
			args: { doc: frm.doc },
		});
		const available = ((r.message && r.message.create_based_on) || []).length > 0;
		if (!available) return;
		frm.add_custom_button(
			__("Видатковий ордер"),
			() => {
				frappe.new_doc("Warehouse Issue Order", {
					basis_document_type: "Stock Write-off",
					basis_document: frm.doc.name,
				});
			},
			__("Створити на підставі")
		);
	},
});
