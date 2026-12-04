// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Заповнити» of «Графік відпусток» (T-2560, docs/зарплата/графік-відпусток.md).
frappe.ui.form.on("Vacation Schedule", {
	refresh(frm) {
		frm.add_custom_button(__("Заповнити"), () => {
			if (!frm.doc.organization || !frm.doc.year) return frappe.msgprint(__("Заповніть організацію і рік"));
			frappe
				.xcall("beeone_app.payroll.doctype.vacation_schedule.vacation_schedule.fill", {
					organization: frm.doc.organization,
					year: frm.doc.year,
				})
				.then((rows) => {
					frm.clear_table("rows");
					(rows || []).forEach((r) => frm.add_child("rows", r));
					frm.refresh_field("rows");
					frm.dirty();
				});
		});
	},
});
