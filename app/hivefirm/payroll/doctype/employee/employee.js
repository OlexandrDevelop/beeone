// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Commands of the personnel documents and the last accruals (ZAR-012).
const EMPLOYEE_LIST = "hivefirm.payroll.doctype.employee.employee_list";

frappe.ui.form.on("Employee", {
	refresh(frm) {
		// the number is mandatory but given by the server at the first save (співробітники.md, «Табельний номер»)
		frm.toggle_reqd("employee_number", false);
		if (frm.is_new()) return;
		const command = (label, kind) =>
			frm.add_custom_button(__(label), () =>
				frappe.call({
					method: `${EMPLOYEE_LIST}.make_hr_document`,
					args: { employee: frm.doc.name, kind },
					callback: (r) => {
						if (!r.message) return;
						const doc = frappe.model.sync(r.message)[0];
						frappe.set_route("Form", doc.doctype, doc.name);
					},
				})
			);
		command("Hire Employee", "hire");
		command("Transfer Employee", "transfer");
		command("Dismiss", "dismissal");
		show_recent_accruals(frm);
	},
});

function show_recent_accruals(frm) {
	const tab = frm.get_tab && frm.get_tab("accruals_tab");
	if (!tab) return;
	frappe.call({
		method: `${EMPLOYEE_LIST}.recent_accruals`,
		args: { employee: frm.doc.name },
		callback: (r) => {
			const esc = frappe.utils.escape_html;
			const rows = (r.message || [])
				.map(
					(x) =>
						`<tr><td>${esc(frappe.datetime.str_to_user(x.posting_date) || "")}</td><td>${esc(x.pay_period || "")}</td><td>${esc(
							x.earning_kind || ""
						)}</td><td class="text-right">${format_number(x.amount)}</td></tr>`
				)
				.join("");
			const wrapper = $(tab.wrapper);
			wrapper.find(".hf-recent-accruals").remove();
			$(`<table class="hf-recent-accruals table table-bordered"><tbody>${rows}</tbody></table>`).appendTo(wrapper);
		},
	});
}
