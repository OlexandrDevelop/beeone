// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Warehouse Receipt Order list (SKL-066): columns number, date, warehouse, basis, counterparty, responsible;
// filters warehouse, basis type, period, «Лише мої».
frappe.listview_settings["Warehouse Receipt Order"] = {
	add_fields: [
		"posting_date", "posting_time", "warehouse", "basis_doctype", "basis_document", "counterparty",
		"responsible", "docstatus",
	],
	order_by: "posting_date desc, posting_time desc, name desc",

	onload(listview) {
		listview.page.add_field({
			fieldname: "warehouse",
			fieldtype: "Link",
			options: "Business Unit",
			label: __("Склад"),
			change() {
				listview.filter_area.remove("warehouse");
				const value = this.get_value();
				if (value) listview.filter_area.add([["Warehouse Receipt Order", "warehouse", "=", value]]);
			},
		});
		listview.page.add_field({
			fieldname: "basis_doctype",
			fieldtype: "Link",
			options: "DocType",
			label: __("Тип підстави"),
			change() {
				listview.filter_area.remove("basis_doctype");
				const value = this.get_value();
				if (value) listview.filter_area.add([["Warehouse Receipt Order", "basis_doctype", "=", value]]);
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
					listview.filter_area.add([["Warehouse Receipt Order", "posting_date", "between", [value[0], value[1]]]]);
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
						listview.filter_area.add([["Warehouse Receipt Order", "responsible", "=", employee || "-"]]);
					});
				}
			},
		});
		listview.page.add_inner_button(__("Очікувані надходження"), () => show_pending_receipts(listview));
	},
};

// Storekeeper's workplace: the expected receipts of a warehouse with a button that creates the order
function show_pending_receipts(listview) {
	const dialog = new frappe.ui.Dialog({
		title: __("Очікувані надходження"),
		fields: [
			{
				fieldname: "warehouse",
				fieldtype: "Link",
				options: "Business Unit",
				label: __("Склад"),
				reqd: 1,
				change() {
					load(this.get_value());
				},
			},
			{ fieldname: "list", fieldtype: "HTML" },
		],
	});
	const base = "beeone_app.inventory.doctype.warehouse_receipt_order.warehouse_receipt_order_list.";
	function load(warehouse) {
		const wrap = dialog.get_field("list").$wrapper.empty();
		if (!warehouse) return;
		frappe.call({
			method: base + "get_pending_receipts",
			args: { warehouse },
			callback(r) {
				(r.message || []).forEach((row) => {
					const line = $(`<div class="flex justify-between" style="margin-bottom:6px">
						<span>${frappe.utils.escape_html(`${row.basis_doctype || ""} ${row.basis_document}`)} — ${flt(row.qty)}</span>
						<button class="btn btn-xs btn-primary">${__("Створити ордер")}</button></div>`).appendTo(wrap);
					line.find("button").on("click", () => {
						frappe.call({
							method: base + "create_from_pending",
							args: { warehouse, basis_doctype: row.basis_doctype, basis_document: row.basis_document },
							callback(res) {
								if (res.message) frappe.set_route("Form", "Warehouse Receipt Order", res.message);
							},
						});
					});
				});
			},
		});
	}
	dialog.show();
}

// Document form: tab «Товари» commands — «Заповнити за підставою», «Сканер штрихкодів», «Серійні номери»
frappe.ui.form.on("Warehouse Receipt Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.fields_dict.inventory.grid.add_custom_button(__("Заповнити за підставою"), () => {
			if (!frm.doc.basis_document) {
				frappe.msgprint(__("Вкажіть документ-підставу"));
				return;
			}
			frm.trigger("basis_document");
		});
		frm.fields_dict.inventory.grid.add_custom_button(__("Сканер штрихкодів"), () => {
			frappe.prompt({ fieldname: "barcode", fieldtype: "Data", label: __("Штрихкод"), reqd: 1 }, (v) => {
				frappe.call({
					method: "frappe.client.get_value",
					args: { doctype: "Item Barcode", filters: { barcode: v.barcode }, fieldname: "item" },
					callback(r) {
						if (!r.message || !r.message.item) {
							frappe.msgprint(__("Штрихкод не знайдено"));
							return;
						}
						const row = frm.add_child("inventory", { item: r.message.item });
						frm.refresh_field("inventory");
						frappe.model.trigger("item", r.message.item, row);
					},
				});
			});
		});
		frm.fields_dict.serial_numbers.grid.add_custom_button(__("Серійні номери"), () => {
			frm.scroll_to_field("serial_numbers");
		});
	},
});
