// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// «Розрахувати» (T-2559, docs/зарплата/лікарняний.md): the average pay and the amounts by months; a changed row of the
// period becomes «entered by hand» and is kept by the next calculation.
frappe.ui.form.on("Sick Leave", {
	employee(frm) {
		frm.set_value({ recent_service_confirmed: 0, recent_service_auto: 0 });
		refresh_sick_insurance(frm);
	},
	date_from(frm) {
		frm.set_value({ recent_service_confirmed: 0, recent_service_auto: 0 });
		refresh_sick_insurance(frm);
	},
	insurance_manual: refresh_sick_insurance,
	benefit_manual: refresh_sick_insurance,
	care_for_chornobyl_child: refresh_sick_insurance,
	refresh(frm) {
		// T-2594: the data of «Заява-розрахунок» for the PFU portal (a JSON file and the print for manual entry)
		if (frm.doc.docstatus === 1 && frm.doc.fund_days > 0) {
			frm.add_custom_button(__("Дані для порталу ПФУ"), () => beeone_pfu_claim_data([frm.doc.name]));
		}
		if (frm.doc.docstatus !== 0) return;
		frm.add_custom_button(__("Розрахувати"), () =>
			frappe
				.xcall("beeone_app.payroll.doctype.vacation.vacation.calculate", { doc: frm.doc })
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
	return frappe.xcall("beeone_app.payroll.doctype.vacation.vacation.calculate", { doc: frm.doc }).then((doc) => {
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

function beeone_pfu_claim_data(names) {
	return frappe.xcall("beeone_app.payroll.pfu_eln.claim_data", { names }).then((file) => {
		const link = document.createElement("a");
		link.href = URL.createObjectURL(new Blob([file.content], { type: "application/json;charset=utf-8" }));
		link.download = file.filename;
		link.click();
		URL.revokeObjectURL(link.href);
	});
}
