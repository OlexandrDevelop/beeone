// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Форма елемента: шапка — Найменування, Контрагент, Організація, Вид договору, номер, дата, дійсний до; групи
// «Розрахунки», «Ціни і знижки», «Додатково». Застарілі «Строк оплати, днів» і «Ліміт заборгованості» приховані
// (обчислюються з умов оплати й кредитних ліній). Видимість і доступ полів — за серверним правилом
// (visible_fields / read_only_fields): вид договору, функціональні опції, ролі.
// Команди: «Записати і закрити», «Зробити основним», «Створити на підставі» (Замовлення покупця /
// Замовлення постачальнику залежно від виду).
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

	after_save(frm) {
		// the open card of the counterparty shows the list of its contracts (counterparty.js)
		$(".cp-contracts")
			.filter((i, el) => el.dataset.counterparty === frm.doc.counterparty)
			.trigger("contracts-changed");
	},

	refresh(frm) {
		frm.trigger("apply_form_state");
		if (frm.is_new()) {
			return;
		}
		frm.add_custom_button(__("Make Main"), () => {
			frappe
				.xcall("beeone_app.counterparties.contracts.make_main", { contract: frm.doc.name })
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

	contract_kind(frm) {
		frm.trigger("apply_form_state");
	},

	apply_form_state(frm) {
		const method =
			"beeone_app.counterparties.doctype.counterparty_contract.counterparty_contract.get_form_state";
		const { name, contract_kind, creation } = frm.doc;
		frappe.xcall(method, { doc: { name, contract_kind, creation } }).then((state) => {
			if (!state || frm.doc.contract_kind !== contract_kind) {
				return;
			}
			const hidden = new Set(state.hidden || []);
			const read_only = new Set(state.read_only || []);
			const stateful = [...hidden, ...(frm._contract_stateful || [])];
			frm._contract_stateful = [...new Set(stateful)];
			frm._contract_stateful.forEach((field) => frm.toggle_display(field, !hidden.has(field)));
			["counterparty", "credit_lines"].forEach((field) =>
				frm.set_df_property(field, "read_only", read_only.has(field) ? 1 : 0)
			);
		});
	},
});
