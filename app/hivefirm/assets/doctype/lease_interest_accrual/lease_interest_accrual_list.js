// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Lease Interest Accrual list (MAI-067): date, number, agreement, schedule date, interest; states Draft → Posted → Cancelled.
const LIA_STATES = [
	[__("Чернетка"), "orange"],
	[__("Проведено"), "green"],
	[__("Скасовано"), "red"],
];

frappe.listview_settings["Lease Interest Accrual"] = {
	add_fields: ["posting_date", "lease", "schedule_date", "amount", "docstatus", "organization", "deletion_mark"],
	get_indicator(doc) {
		const [label, color] = LIA_STATES[doc.docstatus] || LIA_STATES[0];
		return [label, color, `docstatus,=,${doc.docstatus}`];
	},
	onload() {
		const organization = frappe.meta.get_docfield("Lease Interest Accrual", "organization");
		if (organization) organization.in_standard_filter = 1;
	},
};
