// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.ui.form.on("Acquiring Terminal", {
	setup(frm) {
		frm.hivefirm_field_groups = {
			"Основне": ["organization", "acquirer", "acquirer_contract", "terminal_id"],
			"Зарахування": ["bank_account", "currency"],
			"Комісія": [
				"commission_percent",
				"commission_percent_debit",
				"commission_percent_credit",
				"commission_expense_item",
				"commission_withheld",
			],
		};
	},

	refresh(frm) {
		const groups = {
			"Основне": ["organization", "acquirer", "acquirer_contract", "terminal_id"],
			"Зарахування": ["bank_account", "currency"],
			"Комісія": [
				"commission_percent",
				"commission_percent_debit",
				"commission_percent_credit",
				"commission_expense_item",
				"commission_withheld",
			],
		};
		frm.hivefirm_field_groups = groups;

		for (const [label, fields] of Object.entries(groups)) {
			fields.forEach((fieldname) => {
				const field = frm.get_field(fieldname);
				if (field && field.df) {
					field.df.description = field.df.description || label;
				}
			});
		}

		const has_commission = flt(frm.doc.commission_percent) > 0 ||
			flt(frm.doc.commission_percent_debit) > 0 ||
			flt(frm.doc.commission_percent_credit) > 0;
		frm.toggle_display("commission_expense_item", has_commission);
		frm.toggle_display("commission_withheld", has_commission);
		frm.toggle_reqd("commission_expense_item", has_commission);
	},

	commission_percent(frm) {
		frm.trigger("refresh");
	},

	commission_percent_debit(frm) {
		frm.trigger("refresh");
	},

	commission_percent_credit(frm) {
		frm.trigger("refresh");
	},
});
