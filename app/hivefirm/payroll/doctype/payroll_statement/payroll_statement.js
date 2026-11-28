// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// State commands (ZAR-081); «Створити виплату» opens the draft payout made on the server (ZAR-084).
frappe.ui.form.on("Payroll Statement", {
	refresh(frm) {
		if ((frm.doc.state === "draft" || frm.is_new()) && frm.doc.statement_kind !== "deposited") {
			frm.add_custom_button(__("Заповнити за боргом"), () => hivefirm_fill(frm, "fill_by_debt_command"), __("Заповнити"));
			frm.add_custom_button(__("Заповнити за нарахуванням"), () => hivefirm_fill(frm, "fill_by_accrual_command"), __("Заповнити"));
		}
		if (frm.is_new()) return;
		if (frm.doc.state === "draft") {
			frm.add_custom_button(__("Затвердити"), () => hivefirm_state(frm, "approve"));
		}
		if (frm.doc.state === "approved") {
			frm.add_custom_button(__("Повернути в чернетку"), () => hivefirm_state(frm, "back_to_draft"));
		}
		if (["approved", "partially_paid"].includes(frm.doc.state)) {
			frm.add_custom_button(__("Створити виплату"), () => hivefirm_payout(frm));
			if (frm.doc.payout_method === "cash" && frm.doc.statement_kind === "wages") {
				frm.add_custom_button(__("Депонувати"), () => {
					const selected = frm.get_selected().employees || [];
					const employees = (frm.doc.employees || []).filter(r => selected.includes(r.name)).map(r => r.employee);
					const run = () => frappe.call({
						method: "hivefirm.payroll.deposits.deposit_unpaid",
						args: { name: frm.doc.name, employees },
						callback(r) { if (r.message) frappe.set_route("Form", "Payroll Deposit", r.message); },
					});
					if (frm.is_dirty()) frm.save().then(run); else run();
				});
			}
		}
	},
});

// a dirty form is saved first, then the command runs on the server and the form is reloaded
function hivefirm_state(frm, method) {
	const run = () => frm.call(method).then(() => frm.reload_doc());
	if (frm.is_dirty()) {
		frm.save().then(run);
	} else {
		run();
	}
}

// the draft Cash Payment / Bank Payment comes from the server; a dirty form is saved first
function hivefirm_payout(frm) {
	const run = () =>
		frappe.call({
			method: "hivefirm.payroll.doctype.payroll_statement.payroll_statement.make_payout",
			args: { name: frm.doc.name },
			callback(r) {
				if (r.message) {
					frappe.model.sync(r.message);
					frappe.set_route("Form", r.message.doctype, r.message.name);
				}
			},
		});
	if (frm.is_dirty()) {
		frm.save().then(run);
	} else {
		run();
	}
}

const FILL_API_PAYROLL_STATEMENT = "hivefirm.payroll.statement_fill.";

// the table is refilled from the server; a non-empty table is replaced only after the user confirms
function hivefirm_fill(frm, method) {
	if (method === "fill_by_accrual_command" && !frm.doc.payroll_accrual) {
		frappe.msgprint(__("Не заповнено поле „{0}“", [__("Нарахування")]));
		return;
	}
	const run = () =>
		frappe.call({
			method: FILL_API_PAYROLL_STATEMENT + method,
			args: { doc: frm.doc },
			callback(r) {
				const result = r.message || {};
				frm.clear_table("employees");
				(result.employees || []).forEach((row) => frm.add_child("employees", row));
				frm.refresh_field("employees");
				frm.dirty();
				(result.warnings || []).forEach((text) => frappe.show_alert({ message: text, indicator: "orange" }));
			},
		});
	if ((frm.doc.employees || []).length) {
		frappe.confirm(__("Перезаповнити список „Працівники“?"), run);
	} else {
		run();
	}
}
