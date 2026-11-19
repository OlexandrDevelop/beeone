// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-195: form commands «Заповнити за авансами», «Провести», «Друк» (print format expense_report_form),
// «Створити на підставі» (ПКО, ВКО) for a posted report; a negative balance is red.
const EXPENSE_REPORT_BASIS_TARGETS = ["Cash Receipt", "Cash Payment"];

frappe.ui.form.on("Expense Report", {
	setup(frm) {
		// the menu «Створити на підставі» is drawn below: only the posted report, only ПКО and ВКО
		frm.beeone_basis_custom = true;
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Заповнити за авансами"), () => hivefirm_expense_report_fill_advances(frm), __("Команди"));
			if (!frm.is_new()) {
				frm.add_custom_button(__("Провести"), () => frm.savesubmit(), __("Команди"));
			}
		}
		if (!frm.is_new()) {
			frm.add_custom_button(__("Друк"), () => {
				frm.meta.default_print_format = "expense_report_form";
				frm.print_doc();
			}, __("Команди"));
		}
		if (frm.doc.docstatus === 1 && window.beeone && beeone.basis) {
			const group = __("Створити на підставі");
			beeone.basis
				.entries(frm)
				.filter((entry) => EXPENSE_REPORT_BASIS_TARGETS.includes(entry.target))
				.forEach((entry) => frm.add_custom_button(__(entry.label), () => beeone.basis.create(frm, entry), group));
		}
		hivefirm_expense_report_paint_balance(frm);
	},

	balance_total(frm) {
		hivefirm_expense_report_paint_balance(frm);
	},
});

function hivefirm_expense_report_paint_balance(frm) {
	const field = frm.get_field("balance_total");
	if (field && field.$wrapper) {
		field.$wrapper.find(".control-value, .like-disabled-input").css("color", flt(frm.doc.balance_total) < 0 ? "var(--red-500)" : "");
	}
}

function hivefirm_expense_report_fill_advances(frm) {
	// a non-empty table asks for the confirmation first (key `refill_advance_payments` of the server command)
	if ((frm.doc.advance_payments || []).length) {
		frappe.confirm(__("Перезаповнити авансові платежі?"), () => hivefirm_expense_report_call_fill(frm, ["refill_advance_payments"]));
		return;
	}
	hivefirm_expense_report_call_fill(frm, []);
}

function hivefirm_expense_report_call_fill(frm, confirmed) {
	frappe.call({
		method: "hivefirm.money.doctype.expense_report.expense_report_form.fill_advances",
		args: { doc: frm.doc, confirmed },
		callback: (r) => {
			if (!r.message) {
				return;
			}
			Object.assign(frm.doc, r.message);
			frm.refresh_fields();
			frm.dirty();
		},
	});
}
