// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Перший запуск порожньої бази (T-2731, docs/адміністрування/перший-запуск.md): вікно «Почати з демо» /
// «Налаштувати свою організацію» на робочому столі адміністратора і майстер з п'яти кроків.
// Стан — frappe.boot.beeone_first_run ({needed, can_load_demo}); дії — beeone_app.company.first_run.
frappe.provide("beeone_app.first_run");

(function () {
	const API = "beeone_app.company.first_run.";
	const F = beeone_app.first_run;
	const OPTIONS = [
		["use_vat_accounting", "Облік ПДВ"],
		["use_payroll", "Зарплата і кадри"],
		["use_fixed_assets", "Основні засоби"],
		["use_retail", "Роздрібна торгівля"],
		["use_crm", "CRM"],
		["use_production", "Виробництво"],
		["use_multiple_organizations", "Кілька організацій"],
		["use_multi_currency", "Облік у валютах"],
	];

	function done(message, organization) {
		frappe.boot.beeone_first_run = { needed: false, can_load_demo: false, done: true };
		frappe.msgprint({
			title: __("Готово"),
			indicator: "green",
			message: message,
			primary_action: {
				label: __("Оновити сторінку"),
				action: () => window.location.reload(),
			},
		});
	}

	F.load_demo = function () {
		frappe.confirm(
			__("Завантажити демонстраційну організацію з довідниками й проведеними документами поточного місяця?"),
			() =>
				frappe
					.call({ method: API + "load_demo", freeze: true, freeze_message: __("Завантаження демоданих…") })
					.then((r) => {
						const n = ((r.message || {}).documents || []).length;
						done(__("Демодані завантажено: {0} проведених документів. Подивіться ОСВ, залишки запасів і звіт про продажі.", [n]));
					})
		);
	};

	F.wizard = function () {
		const today = frappe.datetime.get_today();
		const steps = [
			{
				title: __("Організація"),
				fields: [
					{ fieldname: "kind", label: __("Вид"), fieldtype: "Select", reqd: 1, default: "legal_entity",
						options: [{ value: "legal_entity", label: __("Юридична особа (ТОВ)") },
							{ value: "individual_entrepreneur", label: __("Фізична особа-підприємець (ФОП)") }] },
					{ fieldname: "title", label: __("Назва"), fieldtype: "Data", reqd: 1 },
					{ fieldname: "code", label: __("ЄДРПОУ / РНОКПП"), fieldtype: "Data", reqd: 1,
						description: __("ТОВ — 8 цифр ЄДРПОУ, ФОП — 10 цифр РНОКПП") },
					{ fieldname: "proprietor_name", label: __("ПІБ підприємця"), fieldtype: "Data",
						depends_on: "eval:doc.kind=='individual_entrepreneur'" },
					{ fieldname: "legal_address", label: __("Юридична адреса"), fieldtype: "Small Text" },
				],
			},
			{
				title: __("Оподаткування"),
				fields: [
					{ fieldname: "tax_system", label: __("Система оподаткування"), fieldtype: "Select", reqd: 1, default: "general",
						options: [{ value: "general", label: __("Загальна") },
							{ value: "simplified_1", label: __("Єдиний податок, 1 група") },
							{ value: "simplified_2", label: __("Єдиний податок, 2 група") },
							{ value: "simplified_3", label: __("Єдиний податок, 3 група") },
							{ value: "simplified_4", label: __("Єдиний податок, 4 група") }] },
					{ fieldname: "vat_payer", label: __("Платник ПДВ"), fieldtype: "Check" },
					{ fieldname: "vat_number", label: __("ІПН платника ПДВ"), fieldtype: "Data", depends_on: "vat_payer" },
					{ fieldname: "vat_return_periodicity", label: __("Декларація з ПДВ"), fieldtype: "Select", default: "month",
						depends_on: "vat_payer",
						options: [{ value: "month", label: __("Щомісяця") }, { value: "quarter", label: __("Щокварталу") }] },
				],
			},
			{
				title: __("Початок обліку"),
				fields: [
					{ fieldname: "accounting_start_date", label: __("Дата початку обліку"), fieldtype: "Date", reqd: 1,
						default: frappe.datetime.month_start(today),
						description: __("Залишки вводяться на день перед цією датою") },
					{ fieldname: "accounting_currency", label: __("Валюта обліку"), fieldtype: "Link", options: "Currency",
						default: "UAH", reqd: 1 },
				],
			},
			{
				title: __("Склад, каса, банк"),
				fields: [
					{ fieldname: "warehouse", label: __("Склад"), fieldtype: "Data", default: __("Основний склад") },
					{ fieldname: "department", label: __("Підрозділ"), fieldtype: "Data", default: __("Основний підрозділ") },
					{ fieldname: "cash_box", label: __("Каса"), fieldtype: "Data", default: __("Основна каса") },
					{ fieldname: "iban", label: __("IBAN рахунку"), fieldtype: "Data", description: __("Необов'язково") },
					{ fieldname: "bank_title", label: __("Назва банку"), fieldtype: "Data", depends_on: "iban" },
				],
			},
			{
				title: __("Можливості"),
				fields: OPTIONS.map(([fieldname, label]) => ({ fieldname, label: __(label), fieldtype: "Check" })),
			},
		];
		let step = 0;
		const values = {};
		let dialog;

		function show() {
			if (dialog) {
				Object.assign(values, dialog.get_values(true) || {});
				dialog.hide();
			}
			const s = steps[step];
			dialog = new frappe.ui.Dialog({
				title: __("Майстер першого запуску — крок {0} з {1}: {2}", [step + 1, steps.length, s.title]),
				fields: s.fields.map((f) => Object.assign({}, f, values[f.fieldname] !== undefined ? { default: values[f.fieldname] } : {})),
				primary_action_label: step === steps.length - 1 ? __("Створити") : __("Далі"),
				primary_action: (v) => {
					Object.assign(values, v);
					if (step < steps.length - 1) {
						step += 1;
						show();
						return;
					}
					finish();
				},
				secondary_action_label: step ? __("Назад") : __("Скасувати"),
				secondary_action: () => {
					if (!step) return dialog.hide();
					step -= 1;
					show();
				},
			});
			if (values.vat_payer && step === 4) dialog.set_value("use_vat_accounting", 1);
			dialog.show();
		}

		function finish() {
			const data = Object.assign({}, values);
			data.options = OPTIONS.map(([f]) => f).filter((f) => data[f]);
			OPTIONS.forEach(([f]) => delete data[f]);
			frappe
				.call({ method: API + "setup", args: { values: data }, freeze: true, freeze_message: __("Створення організації…") })
				.then(() => {
					dialog.hide();
					frappe.boot.beeone_first_run = { needed: false, can_load_demo: false, done: true };
					frappe.msgprint({
						title: __("Організацію створено"),
						indicator: "green",
						message: __("Можна оформлювати прибуткові й видаткові накладні. Якщо облік вели раніше, введіть початкові залишки."),
						primary_action: {
							label: __("Ввести залишки"),
							action: () => (window.location.href = "/app/opening-balance-wizard"),
						},
					});
				});
		}

		show();
	};

	F.start = function () {
		const d = new frappe.ui.Dialog({
			title: __("Ласкаво просимо до BeeOne"),
			fields: [
				{
					fieldtype: "HTML",
					options: `<p>${__("База порожня. Почніть з демонстраційних даних, щоб роздивитися програму, або налаштуйте свою організацію.")}</p>`,
				},
			],
			primary_action_label: __("Налаштувати свою організацію"),
			primary_action: () => {
				d.hide();
				F.wizard();
			},
			secondary_action_label: __("Почати з демо"),
			secondary_action: () => {
				d.hide();
				F.load_demo();
			},
		});
		d.add_custom_action(__("Пізніше"), () => d.hide());
		d.show();
		F.dialog = d;
	};

	$(document).on("app_ready", function () {
		const state = frappe.boot && frappe.boot.beeone_first_run;
		if (state && state.needed) F.start();
	});
})();
