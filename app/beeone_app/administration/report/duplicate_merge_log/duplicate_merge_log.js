// «Журнал заміни дублів» (docs/адміністрування/заміна-дублів-контрагентів.md): записи обробки в журналі реєстрації
frappe.query_reports["Duplicate Merge Log"] = {
	filters: [
		{ fieldname: "period_from", label: __("Період з"), fieldtype: "Date", default: frappe.datetime.add_months(frappe.datetime.get_today(), -1) },
		{ fieldname: "period_to", label: __("Період по"), fieldtype: "Date", default: frappe.datetime.get_today() },
	],
};
