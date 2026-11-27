// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Початкові значення параметрів звітів з меню (UI-003): звіт, відкритий без параметрів, не повинен падати на
 * сервері («Вкажіть період звіту», «Не заповнено параметр звіту: Організація») чи в клієнті («Filter missing»).
 * Порожні параметри періоду й організації заповнюються: період — з початку поточного місяця по сьогодні,
 * організація — остання вибрана користувачем у будь-якому звіті (2026-11-27), до першого вибору — основна організація
 * користувача. Значення з маршруту й власні defaults звіту не змінюються. Організації звіту, який користувач
 * сформував, запам'ятовуються на сервері (hivefirm.company.report_organization).
 */
(function () {
	"use strict";

	const FROM = ["period_from", "date_from", "from_date", "start_date", "period_start", "date_start"];
	const TO = ["period_to", "date_to", "to_date", "end_date", "period_end", "date_end"];

	function fill_defaults(report) {
		const waits = [];
		(report.filters || []).forEach(function (f) {
			const name = f.df && f.df.fieldname;
			const current = f.get_value && f.get_value();
			if (!name || (Array.isArray(current) ? current.length : current)) return;
			let value = null;
			const is_date = ["Date", "Datetime"].includes(f.df.fieldtype);
			if (is_date && FROM.includes(name)) value = frappe.datetime.month_start();
			else if (is_date && TO.includes(name)) value = frappe.datetime.get_today();
			else if (is_organization(f)) return waits.push(fill_organization(f));
			if (value) f.set_input(value);
		});
		return Promise.all(waits);
	}

	const REMEMBER = "hivefirm.company.report_organization.remember";

	function is_organization(f) {
		return f.df && f.df.options === "Organization" && ["Link", "MultiSelectList"].includes(f.df.fieldtype);
	}

	function last_organizations() {
		const last = frappe.boot.hivefirm_report_organizations || [];
		if (last.length) return last;
		const main = frappe.boot.hivefirm_default_organization || frappe.defaults.get_user_default("organization");
		return main ? [main] : [];
	}

	// the last organizations into an empty filter; a list filter with its own choices (organizations with the ledger)
	// takes only those among them
	function fill_organization(f) {
		const last = last_organizations();
		if (!last.length) return;
		// a value put in here is not the user's choice: it is not remembered (a report without the last organization
		// among its choices does not overwrite it)
		if (f.df.fieldtype === "Link") {
			f.__hivefirm_auto = JSON.stringify([last[0]]);
			return f.set_input(last[0]);
		}
		const set = (values) => {
			if (!values.length || (f.get_value() || []).length) return;
			f.__hivefirm_auto = JSON.stringify(values);
			return f.set_value(values);
		};
		const choices = f.df.get_data && f.df.get_data("");
		if (!choices || !choices.then) return set(last);
		return choices.then((options) => {
			const allowed = (options || []).map((o) => (typeof o === "string" ? o : o.value));
			const values = last.filter((v) => allowed.includes(v));
			set(values.length ? values : allowed.length === 1 ? allowed : []);
		});
	}

	// the organizations of a report the user runs become the last choice
	function remember(report) {
		const f = (report.filters || []).find(is_organization);
		let values = f && f.get_value();
		values = (Array.isArray(values) ? values : [values]).filter(Boolean);
		if (!values.length || JSON.stringify(values) === f.__hivefirm_auto) return;
		if (JSON.stringify(values) === JSON.stringify(frappe.boot.hivefirm_report_organizations || [])) return;
		frappe.boot.hivefirm_report_organizations = values;
		frappe.xcall(REMEMBER, { organizations: values }).catch(() => {});
	}

	// the report keeps its own (throttled) refresh from its constructor: it is wrapped on the instance
	function watch(report) {
		if (report.__hivefirm_remember) return;
		const refresh = report.refresh;
		report.refresh = function () {
			if (!this._no_refresh) remember(this);
			return refresh.apply(this, arguments);
		};
		report.__hivefirm_remember = true;
	}

	function wrap() {
		const QueryReport = frappe.views && frappe.views.QueryReport;
		if (!QueryReport || QueryReport.prototype.__hivefirm_defaults) return !!(QueryReport && QueryReport.prototype.__hivefirm_defaults);
		const original = QueryReport.prototype.set_route_filters;
		QueryReport.prototype.set_route_filters = function () {
			watch(this);
			const result = original.apply(this, arguments);
			const done = () => fill_defaults(this);
			return result && result.then ? result.then(done) : done();
		};
		QueryReport.prototype.__hivefirm_defaults = true;
		// a report opened by the first page load may be there before this script: it is watched, and its empty
		// organization filled, here
		const current = frappe.query_report;
		if (current instanceof QueryReport) {
			watch(current);
			const empty = (current.filters || []).some((f) => is_organization(f) && !(f.get_value() || []).length);
			if (empty) Promise.resolve(fill_defaults(current)).then(() => current.refresh());
		}
		return true;
	}

	const timer = setInterval(function () {
		if (wrap()) clearInterval(timer);
	}, 300);
})();
