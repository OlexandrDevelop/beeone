// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Заповнити з чинного» of «Штатний розпис» (T-2595, docs/зарплата/штатний-розпис.md).
frappe.ui.form.on("Staffing Table", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.add_custom_button(__("Заповнити з чинного"), () => {
			if (!frm.doc.organization || !frm.doc.effective_date) return frappe.msgprint(__("Заповніть організацію і дату дії"));
			frappe
				.xcall("beeone_app.payroll.doctype.staffing_table.staffing_table.rows_in_force", {
					organization: frm.doc.organization,
					on_date: frm.doc.effective_date,
				})
				.then((rows) => {
					if (!(rows || []).length) return frappe.msgprint(__("Немає чинного штатного розпису"));
					frm.clear_table("rows");
					rows.forEach((r) => frm.add_child("rows", r));
					frm.refresh_field("rows");
					frm.dirty();
				});
		});
	},
});
