// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Vacation Reserve Inventory list (ZAR-098): date, number, required reserve, delta; status indicator
// «Чернетка → Проведено → Скасовано». The «Заповнити» command lives on the document form.
frappe.listview_settings["Vacation Reserve Inventory"] = {
	add_fields: ["posting_date", "required_amount", "delta", "docstatus"],
	hide_name_column: false,
	order_by: "posting_date desc, posting_time desc, creation desc",
	get_indicator(doc) {
		if (doc.docstatus === 2) return [__("Скасовано"), "red", "docstatus,=,2"];
		return doc.docstatus === 1
			? [__("Проведено"), "green", "docstatus,=,1"]
			: [__("Чернетка"), "orange", "docstatus,=,0"];
	},
};
