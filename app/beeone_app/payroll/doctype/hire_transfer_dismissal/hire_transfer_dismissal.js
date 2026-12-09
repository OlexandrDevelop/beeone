// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Commands of the document (T-2558, кадрове-переміщення.md «Форми»): «Планові нарахування» — the records the posted
// order wrote; «Заповнити поточними» of «Нарахування» — the planned earnings in force of the employees, except «Оклад».
const HTD_FORM = "beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_form";

frappe.ui.form.on("Hire Transfer Dismissal", {
	refresh(frm) {
		// «Утримання і внески» are filled by the document: the accountant corrects only the rate of a row
		frm.set_df_property("withholdings", "cannot_add_rows", 1);
		frm.set_df_property("withholdings", "cannot_delete_rows", 1);
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Planned Earnings"), () =>
				frappe.set_route("List", "Planned Earnings", { basis_document: frm.doc.name })
			);
		}
		if (frm.doc.docstatus === 0 && frm.doc.operation_kind !== "dismissal") {
			frm.add_custom_button(__("Заповнити нарахування поточними"), () => fill_current_earnings(frm));
		}
	},
});

frappe.ui.form.on("Hire Transfer Dismissal Withholding", {
	rate_percent(frm, cdt, cdn) {
		// a rate changed by hand stays on re-save and is used by payroll
		frappe.model.set_value(cdt, cdn, "is_manual", 1);
	},
});

function fill_current_earnings(frm) {
	const employees = [...new Set((frm.doc.employees || []).map((r) => r.employee).filter(Boolean))];
	if (!employees.length) return frappe.msgprint(__("Не заповнено список „Співробітники“"));
	frappe
		.xcall(`${HTD_FORM}.current_earnings`, { employees, on_date: frm.doc.posting_date })
		.then((rows) => {
			frm.clear_table("earnings");
			(rows || []).forEach((r) => frm.add_child("earnings", r));
			frm.refresh_field("earnings");
			frm.dirty();
		});
}
