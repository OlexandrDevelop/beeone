// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

const FOP_BANK_METHOD = "beeone_app.money.page.fop_bank.fop_bank.";

frappe.pages["fop_bank"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "Підключити банк", single_column: true });
	const body = $(page.body);

	function show_banks(banks) {
		body.empty();
		const cards = $('<div class="fop-bank-cards"></div>').appendTo(body);
		banks.forEach((bank) => {
			$(`<div class="fop-bank-card" data-bank="${bank.value}"></div>`)
				.text(bank.label)
				.appendTo(cards)
				.on("click", () => choose(bank, banks));
		});
	}

	function choose(bank, banks) {
		frappe.call({
			method: FOP_BANK_METHOD + "choose_bank",
			args: { bank: bank.value },
			callback: (r) => {
				if (r.message.page) return frappe.set_route(r.message.page);
				show_token_form(bank, r.message, banks);
			},
		});
	}

	function show_token_form(bank, step, banks) {
		body.empty();
		const form = $('<div class="fop-bank-form"></div>').appendTo(body);
		const fields = [];
		if (step.needs_client_id) fields.push({ fieldname: "client_id", fieldtype: "Data", label: "ID", reqd: 1 });
		fields.push({ fieldname: "token", fieldtype: "Password", label: "Токен", reqd: 1 });
		fields.push({ fieldname: "iban", fieldtype: "Data", label: "IBAN (якщо рахунку ще немає)" });
		const group = new frappe.ui.FieldGroup({ fields, body: form[0] });
		group.make();
		page.set_primary_action("Підключити", () => {
			const values = group.get_values();
			if (!values) return;
			frappe.call({
				method: FOP_BANK_METHOD + "connect",
				args: { bank: bank.value, ...values },
				freeze: true,
				callback: () => {
					frappe.show_alert({ message: "Банк підключено. Виписка за 90 днів завантажується у фоні", indicator: "green" });
					show_banks(banks);
				},
			});
		});
	}

	frappe.call({ method: FOP_BANK_METHOD + "get_layout", callback: (r) => show_banks(r.message.banks) });
};
