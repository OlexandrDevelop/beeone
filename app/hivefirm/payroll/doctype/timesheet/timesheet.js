// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Command «Заповнити за графіком» (ZAR-040): the table «Дні» is refilled by А1 on the server.
frappe.ui.form.on("Timesheet", {
	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Заповнити за графіком"), () => hivefirm_timesheet_fill(frm));
		}
	},
});

// a non-empty table is replaced only after the user confirms
function hivefirm_timesheet_fill(frm) {
	const run = () =>
		frm.call("fill_by_schedule").then((r) => {
			const result = r.message || {};
			frm.clear_table("days");
			(result.days || []).forEach((row) => frm.add_child("days", row));
			frm.set_value("total_hours", result.total_hours || 0);
			frm.refresh_field("days");
			frm.dirty();
		});
	if ((frm.doc.days || []).length) {
		frappe.confirm(__("Перезаповнити таблицю „Дні“?"), run);
	} else {
		run();
	}
}
