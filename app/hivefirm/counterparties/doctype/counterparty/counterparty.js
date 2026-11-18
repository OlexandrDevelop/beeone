// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма елемента контрагента (KNT-050): шапка — найменування, вид, ознаки.
// Вкладки (Основне, Договори, Контактні особи, Банківські рахунки, Додатково) — розмітка доктайпу.
// Кнопки: «Записати і закрити», «Досьє», «Створити на підставі», «Створити договір».
frappe.ui.form.on("Counterparty", {
	setup(frm) {
		// Для групи — не вона сама; лише групи без позначки на видалення.
		frm.set_query("parent_counterparty", () => ({
			filters: { is_group: 1, deletion_mark: 0, name: ["!=", frm.doc.name || ""] },
		}));
		frm.set_query("main_contract", () => ({ filters: { counterparty: frm.doc.name, deletion_mark: 0 } }));
		frm.set_query("main_bank_account", () => ({ filters: { counterparty: frm.doc.name, deletion_mark: 0 } }));
	},

	refresh(frm) {
		frm.add_custom_button(__("Save and Close"), () => {
			frm.save().then(() => frappe.set_route("List", "Counterparty"));
		});
		if (frm.is_new() || frm.doc.is_group) {
			return;
		}
		frm.add_custom_button(__("Dossier"), () =>
			frappe.set_route("query-report", "Counterparty Dossier", { counterparty: frm.doc.name })
		);
		frm.add_custom_button(__("Create Contract"), () =>
			frappe.new_doc("Counterparty Contract", { counterparty: frm.doc.name })
		);
		[
			["Customer Order", "Customer Order"],
			["Sales Invoice for Payment", "Invoice for Payment"],
			["Supplier Order", "Supplier Order"],
			["CRM Event", "Event"],
			["Cash Receipt", "Cash Receipt"],
		].forEach(([doctype, label]) => {
			frm.add_custom_button(
				__(label),
				() => frappe.new_doc(doctype, { counterparty: frm.doc.name }),
				__("Create Based On")
			);
		});
	},
});
