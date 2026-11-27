// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Розрахувати» (T-2559, docs/зарплата/лікарняний.md): the average pay and the amounts by months; a changed row of the
// period becomes «entered by hand» and is kept by the next calculation.
frappe.ui.form.on("Sick Leave", {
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

frappe.ui.form.on("Average Earnings Month", {
	earnings(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "is_manual", 1);
	},
	days(frm, cdt, cdn) {
		frappe.model.set_value(cdt, cdn, "is_manual", 1);
	},
});
