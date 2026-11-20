// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Special Wear Monthly Writeoff list (MAI-075): date, number, organization, total.
// Source of truth: docs/майно/списання-вартості-спецодягу.md, «Форми», «Статуси».
const SWMW = "Special Wear Monthly Writeoff";

const SWMW_STATES = {
	0: [__("Чернетка"), "red"],
	1: [__("Проведено"), "blue"],
	2: [__("Скасовано"), "gray"],
};

frappe.listview_settings[SWMW] = {
	add_fields: ["posting_date", "organization", "total_amount", "docstatus"],
	get_indicator(doc) {
		const [label, color] = SWMW_STATES[doc.docstatus] || SWMW_STATES[0];
		return [label, color, `docstatus,=,${doc.docstatus}`];
	},
};

// The command «Заповнити» of the form: a draft shows the calculation without posting or writing movements.
// The form is a part of this document's UI; the list script is loaded together with the doctype, so the form
// handler is registered here (the task's write-set has no separate form script).
frappe.ui.form.on(SWMW, {
	refresh(frm) {
		frm.set_df_property("lines", "read_only", 1);
		if (frm.doc.docstatus !== 0) return;
		frm.add_custom_button(__("Заповнити"), () => {
			if (!frm.doc.posting_date || !frm.doc.organization) {
				frappe.msgprint(__("Вкажіть дату й організацію"));
				return;
			}
			frm.call({ doc: frm.doc, method: "fill", freeze: true }).then(() => frm.refresh_fields());
		});
	},
});
