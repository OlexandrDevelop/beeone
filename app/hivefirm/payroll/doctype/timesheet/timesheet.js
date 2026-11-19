// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Commands «Заповнити за графіком» (ZAR-040) and «Врахувати облік часу» (ZAR-041): the table «Дні» is changed by А1 / А2 on the server.
frappe.ui.form.on("Timesheet", {
	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Заповнити за графіком"), () => hivefirm_timesheet_fill(frm));
			frm.add_custom_button(__("Врахувати облік часу"), () => hivefirm_timesheet_apply_time(frm));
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

// the flag «Врахувати облік робочого часу» is a parameter of the command, not a field of the document
function hivefirm_timesheet_apply_time(frm) {
	frappe.prompt(
		[{ fieldname: "use_time_tracking", fieldtype: "Check", label: __("Врахувати облік робочого часу"), default: 1 }],
		(values) => {
			if (!values.use_time_tracking) {
				return;
			}
			frm.call("apply_worked_time").then((r) => {
				const result = r.message || {};
				frm.clear_table("days");
				(result.days || []).forEach((row) => frm.add_child("days", row));
				frm.set_value("total_hours", result.total_hours || 0);
				frm.refresh_field("days");
				frm.dirty();
			});
		},
		__("Врахувати облік часу"),
	);
}
