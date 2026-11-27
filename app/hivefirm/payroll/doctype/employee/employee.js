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
		show_planned_earnings(frm);
	},
});

// «Оклад і нарахування» (T-2558): the planned earnings in force today and their history with the basis documents
function show_planned_earnings(frm) {
	const field = frm.fields_dict.planned_earnings_html;
	if (!field) return;
	frappe.xcall("hivefirm.payroll.planned.employee_earnings", { employee: frm.doc.name }).then((r) => {
		const esc = frappe.utils.escape_html;
		const date = (d) => esc(frappe.datetime.str_to_user(d) || "");
		const value = (x) => (!r.rates ? "—" : flt(x.percent) ? `${format_number(x.percent)} %` : format_currency(x.amount));
		const basis = (x) =>
			x.basis_document
				? `<a href="${frappe.utils.get_form_link("Hire Transfer Dismissal", x.basis_document)}">${esc(x.basis_document)}</a>`
				: "";
		const current = (r.current || []).length
			? r.current.map((x) => `<tr><td>${esc(x.kind)}</td><td class="text-right">${value(x)}</td><td>${date(x.period)}</td></tr>`).join("")
			: `<tr><td colspan="3" class="text-muted">${__("Немає діючих планових нарахувань")}</td></tr>`;
		const history = (r.history || [])
			.map(
				(x) =>
					`<tr><td>${date(x.period)}</td><td>${esc(x.kind)}</td><td class="text-right">${x.is_active ? value(x) : __("припинено")}</td><td>${basis(x)}</td></tr>`
			)
			.join("");
		const $w = field.$wrapper;
		$w.find(".hf-planned-earnings").remove();
		$(`<div class="hf-planned-earnings">
			<h6>${__("Діє сьогодні")}</h6>
			<table class="table table-bordered"><thead><tr><th>${__("Вид")}</th><th class="text-right">${__("Сума / відсоток")}</th><th>${__("З дати")}</th></tr></thead><tbody>${current}</tbody></table>
			<h6>${__("Історія змін")}</h6>
			<table class="table table-bordered"><thead><tr><th>${__("Дата")}</th><th>${__("Вид")}</th><th class="text-right">${__("Сума / відсоток")}</th><th>${__("Документ")}</th></tr></thead><tbody>${history}</tbody></table>
		</div>`).appendTo($w);
	});
}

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
