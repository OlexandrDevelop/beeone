// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Вивантаження в M.E.Doc» (docs/звітність/вивантаження-medoc.md): the organization, the period and the groups;
// «Показати» lists the documents with their state (ok / the error of the XSD / exported before), «Вивантажити» gives
// one zip of the checked rows (tax_reporting/medoc_export.py, the same export as the button of a form).
frappe.provide("beeone_app.medoc_export");

const MEDOC = "beeone_app.tax_reporting.medoc_export.";

beeone_app.medoc_export.period = function (kind, date) {
	const d = frappe.datetime.str_to_obj(date || frappe.datetime.get_today());
	const ymd = (y, m, day) => frappe.datetime.obj_to_str(new Date(y, m, day));
	if (kind === "month") return [ymd(d.getFullYear(), d.getMonth(), 1), ymd(d.getFullYear(), d.getMonth() + 1, 0)];
	if (kind === "quarter") {
		const q = Math.floor(d.getMonth() / 3) * 3;
		return [ymd(d.getFullYear(), q, 1), ymd(d.getFullYear(), q + 3, 0)];
	}
	if (kind === "year") return [ymd(d.getFullYear(), 0, 1), ymd(d.getFullYear(), 11, 31)];
	return null;
};

const init_medoc_export = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Вивантаження в M.E.Doc"), single_column: true });
	const state = { rows: [], checked: new Set() };
	const key = (r) => `${r.doctype}\u0001${r.name}`;
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));

	const org = page.add_field({ fieldname: "organization", label: __("Організація"), fieldtype: "Link", options: "Organization" });
	const kind = page.add_field({
		fieldname: "period_kind", label: __("Період"), fieldtype: "Select", default: "month",
		options: [
			{ value: "month", label: __("Місяць") }, { value: "quarter", label: __("Квартал") },
			{ value: "year", label: __("Рік") }, { value: "custom", label: __("Довільний") },
		],
		change: () => set_period(from.get_value()),
	});
	const from = page.add_field({ fieldname: "date_from", label: __("З"), fieldtype: "Date" });
	const to = page.add_field({ fieldname: "date_to", label: __("По"), fieldtype: "Date" });
	const shift = (step) => {
		const months = { month: 1, quarter: 3, year: 12 }[kind.get_value()];
		if (months) set_period(frappe.datetime.add_months(from.get_value(), step * months));
	};
	function set_period(date) {
		const range = beeone_app.medoc_export.period(kind.get_value(), date);
		if (!range) return;
		from.set_value(range[0]);
		to.set_value(range[1]);
	}
	const groups = {
		invoices: page.add_field({ fieldname: "invoices", label: __("Податкові накладні"), fieldtype: "Check", default: 1 }),
		adjustments: page.add_field({ fieldname: "adjustments", label: __("Розрахунки коригування"), fieldtype: "Check", default: 1 }),
		reports: page.add_field({ fieldname: "reports", label: __("Регламентовані звіти"), fieldtype: "Check", default: 1 }),
		statistics: page.add_field({ fieldname: "statistics", label: __("Держстат"), fieldtype: "Check", default: 0 }),
	};
	const ready = page.add_field({ fieldname: "ready_only", label: __("Лише готові звіти"), fieldtype: "Check", default: 1 });

	page.add_inner_button("‹", () => shift(-1));
	page.add_inner_button("›", () => shift(1));
	page.set_secondary_action(__("Показати"), () => load());
	page.add_inner_button(__("Вибрати все"), () => {
		state.checked = new Set(state.rows.filter((r) => r.state !== "error").map(key));
		render();
	});
	page.add_inner_button(__("Лише нові"), () => {
		state.checked = new Set(state.rows.filter((r) => r.state === "ok").map(key));
		render();
	});
	page.set_primary_action(__("Вивантажити"), () => {
		const items = state.rows.filter((r) => state.checked.has(key(r))).map((r) => ({ doctype: r.doctype, name: r.name }));
		if (!items.length) return frappe.msgprint(__("Виберіть документи"));
		beeone_app.medoc.export_package(items, 0).then(() => load());
	});

	const $body = $(page.body).html(`<div class="medoc-export" style="padding: 15px;">
		<div class="text-muted small" style="margin-bottom: 10px;">${__(
			"Файли ДПС (windows-1251, перевірені за XSD) для імпорту в M.E.Doc: «Файл → Імпорт» з архіву або папки."
		)}</div><div class="medoc-rows"></div></div>`);

	function load() {
		if (!org.get_value()) return;
		const picked = Object.keys(groups).filter((g) => groups[g].get_value());
		return frappe
			.xcall(MEDOC + "preview", {
				organization: org.get_value(), date_from: from.get_value(), date_to: to.get_value(),
				groups: picked, ready_only: ready.get_value() ? 1 : 0,
			})
			.then((r) => {
				state.rows = r.rows || [];
				state.checked = new Set(state.rows.filter((row) => row.state === "ok").map(key));
				render();
			});
	}

	function status_of(r) {
		if (r.state === "error") return `<span class="indicator-pill red">${__("Помилка")}</span><div class="small text-danger">${esc(r.error)}</div>`;
		if (r.state === "exported")
			return `<span class="indicator-pill blue">${__("Вивантажено {0}", [esc(frappe.datetime.str_to_user(r.exported_at))])}</span>`;
		return `<span class="indicator-pill green">${__("Ок")}</span>`;
	}

	function render() {
		const $rows = $body.find(".medoc-rows");
		if (!state.rows.length) return $rows.html(`<div class="text-muted">${__("За період документів немає")}</div>`);
		const errors = state.rows.filter((r) => r.state === "error").length;
		$rows.html(`<div class="small" style="margin-bottom: 6px;">${__("Документів: {0}, вибрано: {1}, з помилками: {2}", [
			state.rows.length, state.checked.size, errors])}</div>
			<table class="table table-bordered table-condensed"><thead><tr><th></th><th>${__("Тип")}</th><th>${__("Номер або вид")}</th>
			<th>${__("Дата")}</th><th>${__("Контрагент або період")}</th><th class="text-right">${__("Сума")}</th><th>${__("Стан")}</th></tr></thead>
			<tbody>${state.rows.map((r, i) => `<tr>
				<td><input type="checkbox" data-i="${i}" ${state.checked.has(key(r)) ? "checked" : ""} ${r.state === "error" ? "disabled" : ""}></td>
				<td>${esc(__(r.type))}</td>
				<td><a href="/app/${frappe.router.slug(r.doctype)}/${encodeURIComponent(r.name)}">${esc(r.number || r.name)}</a></td>
				<td>${esc(r.date ? frappe.datetime.str_to_user(r.date) : "")}</td><td>${esc(r.party)}</td>
				<td class="text-right">${format_currency(r.amount || 0)}</td><td>${status_of(r)}</td></tr>`).join("")}</tbody></table>`);
		$rows.find("input[type=checkbox]").on("change", (e) => {
			const r = state.rows[$(e.target).data("i")];
			if (e.target.checked) state.checked.add(key(r));
			else state.checked.delete(key(r));
			render();
		});
	}

	frappe.xcall(MEDOC + "defaults").then((d) => {
		org.set_value(d.organization);
		from.set_value(d.date_from);
		to.set_value(d.date_to);
		setTimeout(() => load(), 50);
	});
};

frappe.pages["medoc-export"] = frappe.pages["medoc-export"] || {};
frappe.pages["medoc-export"].on_page_load = init_medoc_export;
frappe.pages["medoc_export"] = frappe.pages["medoc_export"] || {};
frappe.pages["medoc_export"].on_page_load = init_medoc_export;
