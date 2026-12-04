// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма списку контрагентів (KNT-050): колонки, відбори, команди.
// Рядки — `beeone_app.counterparties.api.counterparty_list`; видимість за групами доступу додає сервер.
// Форма вибору: `beeone_app.counterparties.search.pick_counterparties`.
frappe.listview_settings["Counterparty"] = {
	add_fields: [
		"counterparty_name", "code", "edrpou", "itn", "main_phone", "responsible",
		"access_group", "is_group", "is_customer", "is_supplier", "is_other_party", "deletion_mark",
	],
	hide_name_column: true,
	order_by: "is_group desc, counterparty_name asc",

	// Відбори «Покупці», «Постачальники», «Інше», Відповідальний, Сегмент, Група доступу;
	// позначені на видалення приховані («Показувати позначені на видалення» знімає відбір).
	onload(listview) {
		listview.filter_area.add([["Counterparty", "deletion_mark", "=", 0]]);

		["is_customer", "is_supplier", "is_other_party"].forEach((field) => {
			const label = { is_customer: "Customers", is_supplier: "Suppliers", is_other_party: "Other" }[field];
			listview.page.add_inner_button(__(label), () => listview.filter_area.add([["Counterparty", field, "=", 1]]), __("Filters"));
		});
		listview.page.add_inner_button(
			__("Show Marked for Deletion"),
			() => listview.filter_area.remove("deletion_mark"),
			__("Filters")
		);

		listview.page.add_menu_item(__("Create Group"), () => {
			// Група створюється у відкритій групі (відбір за батьком).
			const parent = listview.filter_area.get().find((f) => f[1] === "parent_counterparty");
			frappe.new_doc("Counterparty", { is_group: 1, parent_counterparty: parent ? parent[3] : null });
		});

		const selected_one = () => {
			const items = listview.get_checked_items();
			if (items.length !== 1) {
				frappe.msgprint(__("Select one counterparty"));
				return null;
			}
			return items[0];
		};

		listview.page.add_action_item(__("Dossier"), () => {
			const row = selected_one();
			if (row) {
				frappe.set_route("query-report", "Counterparty Dossier", { counterparty: row.name });
			}
		});

		// Задачі підсистем продажів, закупівель, crm і грошей: документ з уже заповненим контрагентом.
		[
			["Customer Order", "Customer Order"],
			["Sales Invoice for Payment", "Invoice for Payment"],
			["Supplier Order", "Supplier Order"],
			["CRM Event", "Event"],
			["Cash Receipt", "Cash Receipt"],
		].forEach(([doctype, label]) => {
			listview.page.add_action_item(__(label), () => {
				const row = selected_one();
				if (row) {
					frappe.new_doc(doctype, { counterparty: row.name });
				}
			}, __("Create Based On"));
		});

		listview.page.add_action_item(__("Mark for Deletion"), () => {
			listview.get_checked_items().forEach((row) => {
				frappe.db.set_value("Counterparty", row.name, "deletion_mark", 1).then(() => listview.refresh());
			});
		});
	},

	// Форма вибору: не групи і не позначені на видалення; м'який відбір за ознакою задає документ
	// (route_options / link filters), кнопка «Усі контрагенти» його знімає.
	get_form_link_filters() {
		return { is_group: 0, deletion_mark: 0 };
	},
};
