// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Command «Планові нарахування» of the posted document (ZAR-027).
const HR_METHOD = "hivefirm.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal.hr_to_planned_earnings";

frappe.ui.form.on("Hire Transfer Dismissal", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1 || frm.doc.operation_kind === "dismissal") return;
		frm.add_custom_button(__("Planned Earnings"), () => {
			const rows = (frm.doc.employees || []).filter((r) => flt(r.salary_amount) > 0);
			const open = (idx) =>
				frappe.call({
					method: HR_METHOD,
					args: { name: frm.doc.name, row_idx: idx },
					callback: (r) => {
						if (!r.message) return;
						frappe.new_doc("Planned Earnings", {
							employee: r.message.employee,
							period: r.message.period,
							earning_kind: r.message.earning_kind,
							amount: r.message.amount,
						});
					},
				});
			if (rows.length <= 1) return open((rows[0] || (frm.doc.employees || [])[0] || {}).idx || 1);
			frappe.prompt(
				[{ fieldname: "idx", fieldtype: "Select", label: __("Employee"), reqd: 1,
					options: rows.map((r) => `${r.idx}`).join("\n") }],
				(v) => open(v.idx),
				__("Planned Earnings")
			);
		});
	},
});
