// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Rent Accrual list (MAI-082): date, number, organization, total (the columns are in_list_view in the doctype);
// standard states Чернетка → Проведено → Скасовано. The «Заповнити» command belongs to the form (MAI-031).
frappe.listview_settings["Rent Accrual"] = {
	add_fields: ["posting_date", "organization", "total_net", "total_vat", "docstatus"],
	get_indicator(doc) {
		const states = { 0: [__("Чернетка"), "gray"], 1: [__("Проведено"), "blue"], 2: [__("Скасовано"), "red"] };
		const [label, color] = states[doc.docstatus] || states[0];
		return [label, color, "docstatus,=," + doc.docstatus];
	},
	onload(listview) {
		const organization = frappe.meta.get_docfield("Rent Accrual", "organization");
		if (organization) organization.in_standard_filter = 1;
	},
};
