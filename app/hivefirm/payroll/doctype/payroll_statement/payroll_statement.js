// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stub commands: the logic arrives in ZAR-078 and later tasks.
frappe.ui.form.on("Payroll Statement", {
	refresh(frm) {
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
