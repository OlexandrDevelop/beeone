// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма елемента: шапка — Найменування, Контрагент, Організація, Вид договору; групи «Загальне»,
// «Розрахунки», «Ціни і знижки», «Додатково». Команди: «Записати і закрити», «Зробити основним»,
// «Створити на підставі» (Замовлення покупця / Замовлення постачальнику залежно від виду).
// Форма вибору: швидкий пошук за найменуванням і номером (search_fields), «Створити» заповнює
// контрагента й організацію з документа.
frappe.ui.form.on("Counterparty Contract", {
	setup(frm) {
		frm.set_query("counterparty", () => ({ filters: { is_group: 0 } }));
		frm.set_query("counterparty_price_type", () => ({
			filters: { counterparty: frm.doc.counterparty || "", disabled: 0 },
		}));
		frm.set_query("counterparty_bank_account", () => ({
			filters: {
				owner_type: "counterparty",
				owner: frm.doc.counterparty || "",
				deletion_mark: 0,
			},
		}));
	},

	refresh(frm) {
		frm.add_custom_button(__("Save and Close"), () => {
			frm.save().then(() => frappe.set_route("List", "Counterparty Contract"));
		});
		if (frm.is_new()) {
			return;
		}
		frm.add_custom_button(__("Make Main"), () => {
			frappe
				.xcall("hivefirm.counterparties.contracts.make_main", { contract: frm.doc.name })
				.then(() => frm.reload_doc());
		});
		const based_on = (doctype) => () =>
			frappe.new_doc(doctype, {
				organization: frm.doc.organization,
				counterparty: frm.doc.counterparty,
				contract: frm.doc.name,
			});
		const kind = frm.doc.contract_kind;
		if (kind === "with_customer") {
			frm.add_custom_button(__("Customer Order"), based_on("Customer Order"), __("Create Based On"));
		} else if (kind === "with_supplier") {
			frm.add_custom_button(__("Supplier Order"), based_on("Supplier Order"), __("Create Based On"));
		}
	},
});
