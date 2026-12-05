// «Звірка з 1С» (docs/інтеграції/звірка-з-1С.md): проводки документів і підсумки регістрів BeeOne проти 1С
frappe.query_reports["OneC Reconciliation"] = {
	filters: [
		{
			fieldname: "section", label: __("Розділ"), fieldtype: "Select",
			options: [
				{ value: "", label: __("Усі") },
				{ value: "documents", label: __("Проводки документів") },
				{ value: "ledger", label: __("ОСВ") },
				{ value: "stock", label: __("Товари") },
				{ value: "settlements", label: __("Розрахунки з контрагентами") },
				{ value: "money", label: __("Гроші") },
				{ value: "payroll", label: __("Зарплата") },
			],
		},
		{ fieldname: "organization", label: __("Організація"), fieldtype: "Link", options: "Organization" },
		{ fieldname: "month_from", label: __("Місяць з (РРРР-ММ)"), fieldtype: "Data" },
		{ fieldname: "only_differences", label: __("Лише розбіжності"), fieldtype: "Check", default: 1 },
	],
};
