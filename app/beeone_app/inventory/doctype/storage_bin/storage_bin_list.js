// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

frappe.listview_settings["Storage Bin"] = {
	add_fields: ["title", "warehouse", "barcode", "is_default", "is_group", "parent_bin", "deletion_mark"],
	columns: ["title", "warehouse", "barcode", "is_default"],
	hide_name_column: true,
	order_by: "title asc",

	get_indicator(doc) {
		if (doc.deletion_mark) {
			return [__("Deleted"), "red", "deletion_mark,=,1"];
		}
	},

	formatters: {
		title(value, df, doc) {
			const text = frappe.utils.escape_html(value || "");
			return doc && doc.deletion_mark ? `<s>${text}</s>` : text;
		},
	},

	// the catalog is «Комірки» (one of them is «Комірка», the name of the DocType)
	refresh(listview) {
		listview.page.set_title(__("Комірки"));
	},

	onload(listview) {
		// «Створити» і пакетне створення доступні лише з відбором за складом
		const refresh = () => {
			const warehouse = listview.get_filter_value("warehouse");
			listview.page.btn_primary && listview.page.btn_primary.toggle(!!warehouse);
			listview.page.clear_inner_toolbar && listview.page.clear_inner_toolbar();
			if (warehouse) {
				listview.page.add_inner_button(__("Створити комірки пакетом"), () =>
					beeone_app.inventory.bulk_create_bins(listview, warehouse)
				);
			}
		};
		listview.page.wrapper.on("render-complete", refresh);
		refresh();
	},

	// Форма вибору: лише елементи складу документа, без позначених на видалення
	get_form_link_filters() {
		return { is_group: 0, deletion_mark: 0 };
	},
};

frappe.provide("beeone_app.inventory");

beeone_app.inventory.bulk_create_bins = function (listview, warehouse) {
	frappe.prompt(
		[
			{ fieldname: "rack_prefix", label: __("Префікс стелажа"), fieldtype: "Data", reqd: 1 },
			{ fieldname: "racks_from", label: __("Стелажі від"), fieldtype: "Int", reqd: 1, default: 1 },
			{ fieldname: "racks_to", label: __("Стелажі до"), fieldtype: "Int", reqd: 1, default: 1 },
			{ fieldname: "rows_from", label: __("Ряди від"), fieldtype: "Int", reqd: 1, default: 1 },
			{ fieldname: "rows_to", label: __("Ряди до"), fieldtype: "Int", reqd: 1, default: 1 },
			{ fieldname: "shelves_from", label: __("Полиці від"), fieldtype: "Int", reqd: 1, default: 1 },
			{ fieldname: "shelves_to", label: __("Полиці до"), fieldtype: "Int", reqd: 1, default: 1 },
		],
		(v) => {
			frappe.call({
				method: "beeone_app.inventory.doctype.storage_bin.storage_bin.bulk_create_bins",
				args: {
					warehouse,
					rack_prefix: v.rack_prefix,
					racks: [v.racks_from, v.racks_to],
					rows: [v.rows_from, v.rows_to],
					shelves: [v.shelves_from, v.shelves_to],
				},
				callback(r) {
					frappe.show_alert({ message: __("Створено комірок: {0}", [r.message]), indicator: "green" });
					listview.refresh();
				},
			});
		},
		__("Створити комірки пакетом")
	);
};
