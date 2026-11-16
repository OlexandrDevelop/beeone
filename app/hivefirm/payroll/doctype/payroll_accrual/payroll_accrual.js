// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stub commands: the logic arrives in ZAR-048 and later tasks.
frappe.ui.form.on("Payroll Accrual", {
	refresh(frm) {
		if (frm.doc.docstatus === 2) return;
		const stub = () => frappe.msgprint(__("Not implemented yet"));
		if (frm.doc.docstatus === 0 && !frm.is_new()) {
			frm.add_custom_button(__("Заповнити"), stub);
			frm.add_custom_button(__("Розрахувати утримання"), stub);
			frm.add_custom_button(__("Підібрати співробітників"), stub);
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Створити платіжну відомість"), stub);
		}
	},
});
