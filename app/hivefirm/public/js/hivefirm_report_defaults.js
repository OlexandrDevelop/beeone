// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Початкові значення параметрів звітів з меню (UI-003): звіт, відкритий без параметрів, не повинен падати на
 * сервері («Вкажіть період звіту», «Не заповнено параметр звіту: Організація») чи в клієнті («Filter missing»).
 * Порожні параметри періоду й організації заповнюються: період — з початку поточного місяця по сьогодні,
 * організація — основна організація користувача. Значення з маршруту й власні defaults звіту не змінюються.
 */
(function () {
	"use strict";

	const FROM = ["period_from", "date_from", "from_date", "start_date", "period_start", "date_start"];
	const TO = ["period_to", "date_to", "to_date", "end_date", "period_end", "date_end"];

	function fill_defaults(report) {
		(report.filters || []).forEach(function (f) {
			const name = f.df && f.df.fieldname;
			if (!name || (f.get_value && f.get_value())) return;
			let value = null;
			const is_date = ["Date", "Datetime"].includes(f.df.fieldtype);
			if (is_date && FROM.includes(name)) value = frappe.datetime.month_start();
			else if (is_date && TO.includes(name)) value = frappe.datetime.get_today();
			else if (name === "organization" && f.df.fieldtype === "Link") {
				value = frappe.boot.hivefirm_default_organization || frappe.defaults.get_user_default("organization");
			}
			if (value) f.set_input(value);
		});
	}

	function wrap() {
		const QueryReport = frappe.views && frappe.views.QueryReport;
		if (!QueryReport || QueryReport.prototype.__hivefirm_defaults) return !!(QueryReport && QueryReport.prototype.__hivefirm_defaults);
		const original = QueryReport.prototype.set_route_filters;
		QueryReport.prototype.set_route_filters = function () {
			const result = original.apply(this, arguments);
			const done = () => fill_defaults(this);
			return result && result.then ? result.then(done) : done();
		};
		QueryReport.prototype.__hivefirm_defaults = true;
		return true;
	}

	const timer = setInterval(function () {
		if (wrap()) clearInterval(timer);
	}, 300);
})();
