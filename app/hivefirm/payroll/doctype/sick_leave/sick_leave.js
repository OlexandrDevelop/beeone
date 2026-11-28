// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Розрахувати» (T-2559, docs/зарплата/лікарняний.md): the average pay and the amounts by months; a changed row of the
// period becomes «entered by hand» and is kept by the next calculation.
frappe.ui.form.on("Sick Leave", {
	employee(frm) {
		frm.set_value("recent_service_confirmed", 0);
		refresh_sick_insurance(frm);
	},
	date_from(frm) {
		frm.set_value("recent_service_confirmed", 0);
		refresh_sick_insurance(frm);
	},
	insurance_manual: refresh_sick_insurance,
	benefit_manual: refresh_sick_insurance,
	care_for_chornobyl_child: refresh_sick_insurance,
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.add_custom_button(__("Розрахувати"), () =>
			frappe
				.xcall("hivefirm.payroll.doctype.vacation.vacation.calculate", { doc: frm.doc })
				.then((doc) => {
					frappe.model.sync(doc);
					frm.refresh();
					frm.dirty();
				})
		);
	},
});

function refresh_sick_insurance(frm) {
	if (frm.doc.docstatus !== 0 || !frm.doc.employee || !frm.doc.date_from || !frm.doc.date_to) return;
	return frappe.xcall("hivefirm.payroll.doctype.vacation.vacation.calculate", { doc: frm.doc }).then((doc) => {
		frappe.model.sync(doc);
		frm.refresh_fields();
		frm.dirty();
	});
}

frappe.ui.form.on("Average Earnings Month", {
	earnings(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "is_manual", 1);
	},
	days(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "is_manual", 1);
	},
});
