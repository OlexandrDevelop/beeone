// «Перевірка даних 1С» (docs/інтеграції/перевірка-даних-1С.md): сумнівні місця в даних 1С, що приходять обміном
frappe.query_reports["OneC Data Check"] = {
	filters: [
		{
			fieldname: "check", label: __("Перевірка"), fieldtype: "Select",
			options: [
				{ value: "", label: __("Усі") },
				{ value: "overshipped", label: __("Відвантажено більше, ніж замовлено") },
				{ value: "not_in_order", label: __("Товар реалізації не з замовлення") },
				{ value: "erpn_date", label: __("Дата реєстрації в ЄРПН раніше дати ПН") },
				{ value: "iban", label: __("Рахунок не IBAN") },
				{ value: "uktzed", label: __("Код УКТЗЕД неправильної довжини") },
				{ value: "duplicate_name", label: __("Однакові назви в одній групі") },
				{ value: "duplicate_edrpou", label: __("Контрагенти з однаковим ЄДРПОУ") },
				{ value: "not_loaded", label: __("Не перенесено в BeeOne") },
			],
		},
		{ fieldname: "documents_since", label: __("Документи з"), fieldtype: "Date" },
	],
};
