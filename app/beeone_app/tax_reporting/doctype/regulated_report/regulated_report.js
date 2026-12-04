// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Regulated Report form (docs/звітність/регламентований-звіт.md, «Форми»; user 2026-11-24): the choice of the
// organization, the kind and the period stays above the tabs; one command «Заповнити все» fills and checks the report
// (tax_reporting.fill) and the tab «Декларація» shows the form as it is filed (tax_reporting.view).
frappe.provide("beeone_app");

beeone.form.LAYOUTS["Regulated Report"] = {
	kind: "document",
	head: ["report_kind"],
	header_fields: ["organization", "report_kind", "periodicity", "year", "period_number", "period_from", "period_to", "report_type"],
	groups: [
		{ key: "form", label: "Декларація", fields: ["form_view"] },
		{ key: "rows", label: "Показники", fields: [], tables: ["rows"] },
		{ key: "appendices", label: "Додатки", fields: [], tables: ["appendices", "appendix_rows"] },
		{ key: "checks", label: "Перевірки", fields: [], tables: ["checks"] },
		{
			key: "more",
			label: "Additional",
			fields: [
				"posting_date", "posting_time", "status", "tax_office_code", "signer", "responsible", "regime", "vat_payer",
				"form_version", "amount_to_pay", "amount_refund", "filing_deadline", "payment_deadline",
				"correction_number", "original_report", "correction_reason", "comment", "parameters_snapshot",
			],
		},
	],
	tables: [],
	totals: [["amount_to_pay", "До сплати", true], ["amount_refund", "До повернення"]],
};

beeone_app.regulated_report = {
	show(frm) {
		const html = (frm.doc.__onload && frm.doc.__onload.form_view) || "";
		const field = frm.fields_dict.form_view;
		if (field && field.$wrapper) field.$wrapper.html(html);
	},
	fill(frm) {
		const run = () =>
			frappe
				.call({ doc: frm.doc, method: "fill_all", freeze: true, freeze_message: __("Заповнення і перевірка звіту…") })
				.then(() => frm.reload_doc())
				.then(() => {
					frappe.show_alert({ message: __("Звіт заповнено і перевірено"), indicator: "green" });
				});
		// a new or changed document is written first: the server fills the saved one
		if (frm.is_new() || frm.is_dirty()) frm.save().then(run);
		else run();
	},
};

frappe.ui.form.on("Regulated Report", {
	refresh(frm) {
		beeone_app.regulated_report.show(frm);
		if (frm.doc.docstatus === 0 && !["signed", "sent", "accepted"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Заповнити все"), () => beeone_app.regulated_report.fill(frm));
		}
	},
	onload_post_render(frm) {
		beeone_app.regulated_report.show(frm);
	},
});
