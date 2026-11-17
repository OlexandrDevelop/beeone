// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stub commands: the logic arrives in ZAR-048 and later tasks.
frappe.ui.form.on("Payroll Accrual", {
	refresh(frm) {
		if (frm.doc.docstatus === 2) return;
		const stub = () => frappe.msgprint(__("Not implemented yet"));
		if (frm.doc.docstatus === 0 && !frm.is_new()) {
			frm.add_custom_button(__("Заповнити"), () => hivefirm_accrual_command(frm, "fill", {}));
			frm.add_custom_button(__("Розрахувати утримання"), stub);
			frm.add_custom_button(__("Підібрати співробітників"), () => hivefirm_pick_employees(frm));
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Створити платіжну відомість"), stub);
		}
	},
});

const FILL_API = "hivefirm.payroll.accrual_fill.";

function hivefirm_accrual_command(frm, method, args) {
	frappe.call({
		method: FILL_API + method,
		args: Object.assign({ doc: frm.doc }, args),
		callback(r) {
			const result = r.message || {};
			frm.clear_table("accruals");
			(result.accruals || []).forEach((row) => frm.add_child("accruals", row));
			frm.refresh_field("accruals");
			frm.dirty();
			(result.warnings || []).forEach((text) => frappe.show_alert({ message: text, indicator: "orange" }));
		},
	});
}

function hivefirm_pick_employees(frm) {
	frappe.call({
		method: FILL_API + "pickable_employees",
		args: { doc: frm.doc },
		callback(r) {
			const options = (r.message || []).map((e) => ({ label: e.title, value: e.name }));
			const dialog = new frappe.ui.Dialog({
				title: __("Підібрати співробітників"),
				fields: [{ fieldtype: "MultiCheck", fieldname: "employees", label: __("Співробітники"), options, columns: 1 }],
				primary_action_label: __("Додати"),
				primary_action(values) {
					dialog.hide();
					hivefirm_accrual_command(frm, "pick", { employees: dialog.fields_dict.employees.get_checked_options() });
				},
			});
			dialog.show();
		},
	});
}
