// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stub commands: the logic arrives in ZAR-078 and later tasks.
frappe.ui.form.on("Payroll Statement", {
	refresh(frm) {
		if (frm.doc.state === "draft" || frm.is_new()) {
			frm.add_custom_button(__("Заповнити за боргом"), () => hivefirm_fill(frm, "fill_by_debt_command"), __("Заповнити"));
			frm.add_custom_button(__("Заповнити за нарахуванням"), () => hivefirm_fill(frm, "fill_by_accrual_command"), __("Заповнити"));
		}
		if (frm.is_new()) return;
		const stub = () => frappe.msgprint(__("Not implemented yet"));
		if (frm.doc.state === "draft") {
			frm.add_custom_button(__("Затвердити"), stub);
		}
		if (frm.doc.state === "approved") {
			frm.add_custom_button(__("Повернути в чернетку"), stub);
		}
		if (["approved", "partially_paid"].includes(frm.doc.state)) {
			frm.add_custom_button(__("Створити виплату"), stub);
		}
	},
});

const FILL_API = "hivefirm.payroll.statement_fill.";

// the table is refilled from the server; a non-empty table is replaced only after the user confirms
function hivefirm_fill(frm, method) {
	if (method === "fill_by_accrual_command" && !frm.doc.payroll_accrual) {
		frappe.msgprint(__("Не заповнено поле „{0}“", [__("Нарахування")]));
		return;
	}
	const run = () =>
		frappe.call({
			method: FILL_API + method,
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
