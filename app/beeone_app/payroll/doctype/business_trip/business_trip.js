// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Розрахувати» and «Авансовий звіт» of the business trip (T-2561, docs/зарплата/відрядження.md).
frappe.ui.form.on("Business Trip", {
	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Розрахувати"), () =>
				frappe.xcall("beeone_app.payroll.doctype.vacation.vacation.calculate", { doc: frm.doc }).then((doc) => {
					frappe.model.sync(doc);
					frm.refresh();
					frm.dirty();
				})
			);
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(
				__("Expense Report"),
				() =>
					frappe.model.open_mapped_doc({
						method: "beeone_app.payroll.doctype.business_trip.business_trip.make_expense_report",
						frm,
					}),
				__("Create")
			);
		}
	},
});
