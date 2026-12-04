// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Commands of the personnel documents and the last accruals (ZAR-012).
const EMPLOYEE_LIST = "beeone_app.payroll.doctype.employee.employee_list";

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
		add_certificate_commands(frm);
		show_recent_accruals(frm);
		show_planned_earnings(frm);
	},
});

// «Довідки» (T-2593): the dialog records the certificate in the journal with a number and opens its print
const CERTIFICATES = "beeone_app.payroll.certificates";

function add_certificate_commands(frm) {
	const group = __("Certificates");
	frm.add_custom_button(__("Income Certificate"), () => certificate_dialog(frm, "income"), group);
	frm.add_custom_button(__("Certificate of Employment"), () => certificate_dialog(frm, "employment"), group);
	frm.add_custom_button(
		__("Certificate Journal"),
		() => frappe.set_route("List", "Employee Certificate", { employee: frm.doc.name }),
		group
	);
}

function certificate_dialog(frm, kind) {
	const income = kind === "income";
	let d = null;
	const fill_period = () =>
		d &&
		frappe
			.xcall(`${CERTIFICATES}.period_for`, { variant: d.get_value("variant"), certificate_date: d.get_value("certificate_date") })
			.then((r) => d.set_values(r));
	const fields = [{ fieldname: "certificate_date", fieldtype: "Date", label: __("Certificate Date"), reqd: 1, default: frappe.datetime.get_today() }];
	if (income) {
		fields.push(
			{
				fieldname: "variant",
				fieldtype: "Select",
				label: __("Variant"),
				reqd: 1,
				default: "subsidy_6",
				options: [
					{ value: "subsidy_6", label: __("For a subsidy (6 months)") },
					{ value: "subsidy_12", label: __("For a subsidy (12 months)") },
					{ value: "bank", label: __("For a bank") },
					{ value: "other", label: __("On demand") },
				],
				onchange: fill_period,
			},
			{ fieldname: "period_from", fieldtype: "Date", label: __("Period From"), reqd: 1 },
			{ fieldname: "period_to", fieldtype: "Date", label: __("Period To"), reqd: 1 }
		);
	} else {
		fields.push({ fieldname: "show_salary", fieldtype: "Check", label: __("Show Salary") });
	}
	fields.push({ fieldname: "purpose", fieldtype: "Data", label: __("Presented To") });
	d = new frappe.ui.Dialog({
		title: income ? __("Income Certificate") : __("Certificate of Employment"),
		fields,
		primary_action_label: __("Print"),
		primary_action(values) {
			frappe.xcall(`${CERTIFICATES}.issue_certificate`, { employee: frm.doc.name, certificate_kind: kind, ...values }).then((r) => {
				d.hide();
				const url = `/printview?doctype=${encodeURIComponent("Employee Certificate")}&name=${encodeURIComponent(r.name)}&format=${encodeURIComponent(r.print_format)}&trigger_print=1`;
				window.open(frappe.urllib.get_full_url(url));
			});
		},
	});
	d.show();
	if (income) fill_period();
}

// «Оклад і нарахування» (T-2558): the planned earnings in force today and their history with the basis documents
function show_planned_earnings(frm) {
	const field = frm.fields_dict.planned_earnings_html;
	if (!field) return;
	frappe.xcall("beeone_app.payroll.planned.employee_earnings", { employee: frm.doc.name }).then((r) => {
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
