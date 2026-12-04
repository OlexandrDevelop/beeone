// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Customs Import Declaration (ZAK-048): the list shows date, declaration number, supplier, duty and import VAT;
// the status is «Чернетка» → «Проведено» → «Скасовано».
frappe.listview_settings["Customs Import Declaration"] = {
	add_fields: ["posting_date", "declaration_number", "supplier", "duty_total", "vat_total", "docstatus"],

	get_indicator(doc) {
		const status = doc.docstatus === 2 ? "Скасовано" : doc.docstatus === 1 ? "Проведено" : "Чернетка";
		const colors = { "Чернетка": "gray", "Проведено": "blue", "Скасовано": "red" };
		return [__(status), colors[status], "docstatus,=," + doc.docstatus];
	},
};
