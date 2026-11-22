// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Form commands (ZAR-075): Заповнити, Розрахувати утримання, Підібрати співробітників (draft);
// Перерахувати наступні, Створити платіжну відомість (posted). Tabs are defined in the DocType.
frappe.ui.form.on("Payroll Accrual", {
	refresh(frm) {
		if (frm.doc.docstatus === 2) return;
		if (frm.doc.docstatus === 0 && !frm.is_new()) {
			frm.add_custom_button(__("Заповнити"), () => hivefirm_accrual_command(frm, "fill", {}));
			frm.add_custom_button(__("Розрахувати утримання"), () => hivefirm_recalc_deductions(frm));
			frm.add_custom_button(__("Підібрати співробітників"), () => hivefirm_pick_employees(frm));
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Перерахувати наступні"), () => hivefirm_recalc_following(frm));
			frm.add_custom_button(__("Створити платіжну відомість"), () => hivefirm_create_statement(frm));
		}
	},
});

const FILL_API_PAYROLL_ACCRUAL = "hivefirm.payroll.accrual_fill.";

function hivefirm_accrual_command(frm, method, args) {
	frappe.call({
		method: FILL_API_PAYROLL_ACCRUAL + method,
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

function hivefirm_recalc_deductions(frm) {
	frappe.call({
		method: "hivefirm.payroll.accrual_calc.recalc",
		args: { doc: frm.doc },
		callback(r) {
			const result = r.message || {};
			["deductions", "contributions", "employee_totals"].forEach((table) => {
				frm.clear_table(table);
				(result[table] || []).forEach((row) => frm.add_child(table, row));
				frm.refresh_field(table);
			});
			["total_accrued", "total_withheld", "total_net", "total_ssc"].forEach((f) => frm.set_value(f, result[f]));
			frm.doc.needs_recalc = 0;
			frm.dirty();
		},
	});
}

// the first call only warns with the list; the user confirms to recalculate and repost them in chronological order
function hivefirm_recalc_following(frm) {
	const API = "hivefirm.payroll.accrual_calc.recalc_following";
	frappe.call({
		method: API,
		args: { name: frm.doc.name },
		callback(r) {
			if (!(r.message || []).length) return;
			frappe.confirm(__("Перерахувати наступні документи: {0}?", [r.message.join(", ")]), () =>
				frappe.call({ method: API, args: { name: frm.doc.name, execute: 1 }, callback: () => frm.reload_doc() })
			);
		},
	});
}

function hivefirm_pick_employees(frm) {
	frappe.call({
		method: FILL_API_PAYROLL_ACCRUAL + "pickable_employees",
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

// the statement fills itself from the accrual (organization, month, department, employees by debt)
function hivefirm_create_statement(frm) {
	frappe.model.open_mapped_doc({
		method: "hivefirm.payroll.doctype.payroll_statement.payroll_statement.make_statement_from_accrual",
		frm: frm,
		args: { name: frm.doc.name },
	});
}
