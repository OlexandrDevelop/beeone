// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма елемента: шапка — ПІБ, Контрагент, Основна; групи «Загальне», «Контакти», «Додатково».
// Команди: «Записати і закрити», «Створити на підставі» (Подія, Завдання).
frappe.ui.form.on("Contact Person", {
	setup(frm) {
		// Форма вибору в документах: лише особи контрагента документа, без позначених на видалення.
		frm.set_query("counterparty", () => ({ filters: { is_group: 0 } }));
	},

	refresh(frm) {
		frm.add_custom_button(__("Save and Close"), () => {
			frm.save().then(() => frappe.set_route("List", "Contact Person"));
		});
		if (frm.is_new()) {
			return;
		}
		// Подія приймає й контактну особу; у завданні (Task Entry) такого поля немає.
		const based_on = (doctype, values) => () => frappe.new_doc(doctype, values);
		const base = { counterparty: frm.doc.counterparty };
		frm.add_custom_button(
			__("Event"),
			based_on("CRM Event", { ...base, contact_person: frm.doc.name }),
			__("Create Based On")
		);
		frm.add_custom_button(__("Task"), based_on("Task Entry", base), __("Create Based On"));
	},
});
