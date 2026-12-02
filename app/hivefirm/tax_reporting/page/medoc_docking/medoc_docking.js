// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Медове стикування» (docs/звітність/медове-стикування.md): the page of «Медова стиковка» of 1С in HiveFirm — the tabs
// «Первинні документи», «Податкові документи», «Звітність», «Налаштування»; the period, the organization and the
// counterparty; the table with the marks, the sums and the statuses of M.E.Doc; «Передати в M.E.Doc» through
// HiveFirm Конектор (hivefirm.medoc.transfer), «Оновити статус в ЄРПН», the XML files when there is no connector.
frappe.provide("hivefirm.medoc_docking");

const DOCKING = "hivefirm.tax_reporting.medoc_docking.";
const PREFS = "hivefirm_medoc_docking";

hivefirm.medoc_docking.period = function (kind) {
	const today = frappe.datetime.str_to_obj(frappe.datetime.get_today());
	const ymd = (d) => frappe.datetime.obj_to_str(d);
	const y = today.getFullYear(), m = today.getMonth();
	switch (kind) {
		case "today": return [ymd(today), ymd(today)];
		case "week": {
			const monday = new Date(today);
			monday.setDate(today.getDate() - ((today.getDay() + 6) % 7));
			return [ymd(monday), ymd(today)];
		}
		case "month": return [ymd(new Date(y, m, 1)), ymd(today)];
		case "last_month": return [ymd(new Date(y, m - 1, 1)), ymd(new Date(y, m, 0))];
		case "quarter": return [ymd(new Date(y, Math.floor(m / 3) * 3, 1)), ymd(today)];
		case "year": return [ymd(new Date(y, 0, 1)), ymd(today)];
	}
	return null;
};

const init_medoc_docking = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Медове стикування"), single_column: true });
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const key = (r) => `${r.doctype}\u0001${r.name}`;
	const prefs = Object.assign({ send: 0, open: 1, tab: "tax" }, JSON.parse(localStorage.getItem(PREFS) || "{}"));
	const save_prefs = () => localStorage.setItem(PREFS, JSON.stringify(prefs));
	const state = { settings: {}, tax: [], reports: [], checked: new Set(), checked_reports: new Set(), info: null };

	page.add_inner_button(__("Запуск M.E.Doc"), () =>
		hivefirm.medoc.connector("/v1/launch", {}).then((r) => (r.ok ? check_connector() : hivefirm.medoc.no_connector([]))));
	page.add_inner_button(__("Інструкція"), () => show_help());

	const $root = $(page.body).html(`
		<div class="medoc-docking" style="padding: 12px 15px;">
			<div class="medoc-connector small" style="margin-bottom: 10px;"></div>
			<ul class="nav nav-tabs medoc-tabs" role="tablist">
				<li class="nav-item"><a class="nav-link" data-tab="primary" href="#">${__("Первинні документи")}</a></li>
				<li class="nav-item"><a class="nav-link" data-tab="tax" href="#">${__("Податкові документи")}</a></li>
				<li class="nav-item"><a class="nav-link" data-tab="reports" href="#">${__("Звітність")}</a></li>
				<li class="nav-item"><a class="nav-link" data-tab="settings" href="#">${__("Налаштування")}</a></li>
			</ul>
			<div class="medoc-filters" style="display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: flex-end; padding: 12px 0 6px;"></div>
			<div class="medoc-tab" data-tab="primary"></div>
			<div class="medoc-tab" data-tab="tax"></div>
			<div class="medoc-tab" data-tab="reports"></div>
			<div class="medoc-tab" data-tab="settings"></div>
		</div>`);
	const $filters = $root.find(".medoc-filters");

	// ---------------------------------------------------------------- the filters (as the header of the processing)
	const control = (df) => {
		const $w = $(`<div style="min-width: ${df.width || 160}px;"></div>`).appendTo($filters);
		const c = frappe.ui.form.make_control({ df, parent: $w, render_input: true, only_input: false });
		c.refresh();
		return c;
	};
	const org = control({ fieldname: "organization", label: __("Організація"), fieldtype: "Link", options: "Organization", width: 220,
		change: () => reload() });
	const quick = control({ fieldname: "quick", label: __("Період відбору"), fieldtype: "Select", width: 170,
		options: [
			{ value: "", label: __("Довільний") }, { value: "today", label: __("За сьогодні") },
			{ value: "week", label: __("З початку тижня") }, { value: "month", label: __("З початку місяця") },
			{ value: "last_month", label: __("Минулий місяць") }, { value: "quarter", label: __("З початку кварталу") },
			{ value: "year", label: __("З початку року") },
		],
		change: () => {
			const range = hivefirm.medoc_docking.period(quick.get_value());
			if (!range) return;
			from.set_value(range[0]);
			to.set_value(range[1]).then(() => reload());
		} });
	const from = control({ fieldname: "date_from", label: __("Період:"), fieldtype: "Date", width: 130 });
	const to = control({ fieldname: "date_to", label: __("по"), fieldtype: "Date", width: 130 });
	const party = control({ fieldname: "counterparty", label: __("Контрагент:"), fieldtype: "Link", options: "Counterparty", width: 220 });
	const party_exclude = control({ fieldname: "counterparty_exclude", label: __("крім цього"), fieldtype: "Check", width: 90 });
	const kind = control({ fieldname: "kind", label: __("Тип"), fieldtype: "Select", width: 190,
		options: [
			{ value: "", label: __("Усі податкові документи") }, { value: "invoices", label: __("Податкові накладні") },
			{ value: "adjustments", label: __("Розрахунки коригування") },
		] });
	const ready = control({ fieldname: "ready_only", label: __("Лише готові звіти"), fieldtype: "Check", width: 130, default: 1 });
	ready.set_value(1);
	const $list = $(`<button class="btn btn-default btn-sm">${__("Вивести список")}</button>`)
		.appendTo($("<div></div>").appendTo($filters)).on("click", () => reload());

	// ---------------------------------------------------------------- the tabs
	function show_tab(tab) {
		prefs.tab = tab;
		save_prefs();
		$root.find(".medoc-tabs .nav-link").removeClass("active").filter(`[data-tab=${tab}]`).addClass("active");
		$root.find(".medoc-tab").hide().filter(`[data-tab=${tab}]`).show();
		const filters = tab === "tax" || tab === "reports";
		$filters.toggle(filters);
		$(party.wrapper).parent().toggle(tab === "tax");
		$(party_exclude.wrapper).parent().toggle(tab === "tax");
		$(kind.wrapper).parent().toggle(tab === "tax");
		$(ready.wrapper).parent().toggle(tab === "reports");
		if (tab === "settings") render_settings();
		if (tab === "primary") render_primary();
		if (filters) reload();
	}
	$root.find(".medoc-tabs .nav-link").on("click", (e) => {
		e.preventDefault();
		show_tab($(e.currentTarget).data("tab"));
	});

	// ---------------------------------------------------------------- the connector
	function check_connector() {
		const $c = $root.find(".medoc-connector");
		return hivefirm.medoc.connector("/v1/info", undefined, 4000).then((info) => {
			state.info = info.ok ? info : null;
			if (!info.ok) {
				$c.html(`<span class="indicator-pill red">${__("Конектор не запущено")}</span>
					<a href="#" class="medoc-install" style="margin-left: 8px;">${__("Як встановити")}</a>`);
				$c.find(".medoc-install").on("click", (e) => { e.preventDefault(); hivefirm.medoc.no_connector([]); });
				return;
			}
			const firm = info.running
				? __("M.E.Doc {0}, відкрите підприємство: ЄДРПОУ {1}{2}", [esc(info.medoc), esc(info.edrpou), info.dept ? ", " + __("філія") + " " + esc(info.dept) : ""])
				: __("M.E.Doc не запущено");
			const ours = (state.settings.organizations || {})[org.get_value()] || {};
			const mismatch = info.running && ours.edrpou && info.edrpou && ours.edrpou !== info.edrpou;
			$c.html(`<span class="indicator-pill ${info.running && !mismatch ? "green" : "orange"}">${__("Конектор {0}", [esc(info.connector)])}</span>
				<span style="margin-left: 8px;">${firm}</span>
				${mismatch ? `<div class="text-danger">${__("Підприємство, відкрите в M.E.Doc, не відповідає вибраній організації (ЄДРПОУ {0}). Відкрийте в M.E.Doc потрібне підприємство.", [esc(ours.edrpou)])}</div>` : ""}`);
		});
	}

	// ---------------------------------------------------------------- «Податкові документи»
	function reload() {
		if (!org.get_value() || !from.get_value() || !to.get_value()) return;
		check_connector();
		if (prefs.tab === "tax") {
			return frappe.xcall(DOCKING + "tax_documents", {
				organization: org.get_value(), date_from: from.get_value(), date_to: to.get_value(),
				kind: kind.get_value() || null, counterparty: party.get_value() || null,
				counterparty_exclude: party_exclude.get_value() ? 1 : 0,
			}).then((r) => {
				state.tax = r.rows || [];
				state.checked = new Set([...state.checked].filter((k) => state.tax.some((row) => key(row) === k)));
				render_tax();
			});
		}
		if (prefs.tab === "reports") {
			return frappe.xcall(DOCKING + "reports", {
				organization: org.get_value(), date_from: from.get_value(), date_to: to.get_value(),
				ready_only: ready.get_value() ? 1 : 0,
			}).then((r) => {
				state.reports = r.rows || [];
				render_reports();
			});
		}
	}

	function bottom_panel(id) {
		return `<div class="medoc-bottom" style="display: flex; flex-wrap: wrap; gap: 8px 18px; align-items: center; margin-top: 8px;">
			<div><b>${__("Передача документів:")}</b>
				<label style="margin-left: 8px; font-weight: normal;"><input type="radio" name="send-${id}" value="0"> ${__("Не відправляти")}</label>
				<label style="margin-left: 8px; font-weight: normal;"><input type="radio" name="send-${id}" value="1"> ${__("Підготувати до відправки в ДПС")}</label>
				<label style="margin-left: 8px; font-weight: normal;"><input type="radio" name="send-${id}" value="2"> ${__("Підготувати до відправки Контрагенту")}</label>
			</div>
			<label style="font-weight: normal;"><input type="checkbox" class="medoc-open"> ${__("Після передачі відкрити документи у M.E.Doc")}</label>
		</div>`;
	}

	function render_tax() {
		const $t = $root.find(".medoc-tab[data-tab=tax]");
		const rows = state.tax;
		const checked = rows.filter((r) => state.checked.has(key(r)));
		const sum = (list, f) => list.reduce((s, r) => s + (r[f] || 0), 0);
		$t.html(`
			<div class="medoc-toolbar" style="display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 6px;">
				<button class="btn btn-primary btn-sm medoc-push">${__("Передати в M.E.Doc")}</button>
				<button class="btn btn-default btn-sm medoc-status">${__("Оновити статус в ЄРПН")}</button>
				<button class="btn btn-default btn-sm medoc-show">${__("Відкрити в M.E.Doc")}</button>
				<button class="btn btn-default btn-sm medoc-all">${__("Виділити все")}</button>
				<button class="btn btn-default btn-sm medoc-none">${__("Зняти все")}</button>
				<button class="btn btn-default btn-sm medoc-xml">${__("Зберегти XML")}</button>
			</div>
			<div style="overflow: auto; max-height: calc(100vh - 360px);">
			<table class="table table-bordered table-condensed table-hover" style="margin: 0;">
				<thead style="position: sticky; top: 0; background: var(--card-bg, #fff);"><tr>
					<th style="width: 28px;"><input type="checkbox" class="medoc-check-all" ${rows.length && checked.length === rows.length ? "checked" : ""}></th>
					<th>${__("Тип")}</th><th>${__("№")}</th><th>${__("Дата")}</th><th>${__("Контрагент")}</th><th>${__("ІПН")}</th>
					<th class="text-right">${__("Сума без ПДВ")}</th><th class="text-right">${__("Сума ПДВ")}</th><th class="text-right">${__("Всього")}</th>
					<th>${__("Статус відправки та перевірки")}</th><th>${__("Статус реєстрації ЄРПН")}</th>
				</tr></thead>
				<tbody>${rows.length ? rows.map((r, i) => `<tr data-i="${i}" style="cursor: default;">
					<td><input type="checkbox" class="medoc-check" data-i="${i}" ${state.checked.has(key(r)) ? "checked" : ""}></td>
					<td>${esc(__(r.type))}</td>
					<td><a href="/app/${frappe.router.slug(r.doctype)}/${encodeURIComponent(r.name)}">${esc(r.number || r.name)}</a></td>
					<td>${esc(r.date ? frappe.datetime.str_to_user(r.date) : "")}</td>
					<td>${esc(r.party)}</td><td>${esc(r.tin)}</td>
					<td class="text-right">${format_number(r.base, null, 2)}</td><td class="text-right">${format_number(r.vat, null, 2)}</td>
					<td class="text-right">${format_number(r.total, null, 2)}</td>
					<td>${r.transferred_at ? esc(r.status || __("Передано {0}", [frappe.datetime.str_to_user(r.transferred_at)])) : `<span class="text-muted">${__("Не передано")}</span>`}</td>
					<td>${esc(r.erpn)}</td>
				</tr>`).join("") : `<tr><td colspan="11" class="text-muted text-center">${__("За період документів немає")}</td></tr>`}</tbody>
			</table></div>
			<div class="small" style="margin-top: 6px;">
				${__("Всього:")} <b>${rows.length}</b> &nbsp; ${__("Обрано:")} <b>${checked.length}</b> &nbsp;
				${__("Всього без ПДВ:")} <b>${format_number(sum(checked, "base"), null, 2)}</b> &nbsp;
				${__("Всього ПДВ:")} <b>${format_number(sum(checked, "vat"), null, 2)}</b> &nbsp;
				${__("Всього:")} <b>${format_number(sum(checked, "total"), null, 2)}</b> &nbsp;
				${__("Сформовані в M.E.Doc:")} <b>${rows.filter((r) => r.transferred_at).length}</b>
			</div>
			${bottom_panel("tax")}`);
		$t.find(`input[name=send-tax][value=${cint(prefs.send)}]`).prop("checked", true);
		$t.find(".medoc-open").prop("checked", !!prefs.open);
		$t.find("input[name=send-tax]").on("change", (e) => { prefs.send = cint(e.target.value); save_prefs(); });
		$t.find(".medoc-open").on("change", (e) => { prefs.open = e.target.checked ? 1 : 0; save_prefs(); });
		$t.find(".medoc-check").on("change", (e) => {
			const r = rows[$(e.target).data("i")];
			e.target.checked ? state.checked.add(key(r)) : state.checked.delete(key(r));
			render_tax();
		});
		$t.find(".medoc-check-all").on("change", (e) => {
			state.checked = e.target.checked ? new Set(rows.map(key)) : new Set();
			render_tax();
		});
		$t.find(".medoc-all").on("click", () => { state.checked = new Set(rows.map(key)); render_tax(); });
		$t.find(".medoc-none").on("click", () => { state.checked = new Set(); render_tax(); });
		$t.find("tbody tr[data-i]").on("dblclick", (e) => {
			const r = rows[$(e.currentTarget).data("i")];
			frappe.set_route("Form", r.doctype, r.name);
		});
		const picked = () => rows.filter((r) => state.checked.has(key(r)));
		$t.find(".medoc-push").on("click", () => {
			const items = picked().map((r) => ({ doctype: r.doctype, name: r.name }));
			if (!items.length) return frappe.msgprint(__("Позначте документи для передачі"));
			if (cint(prefs.send) && !confirm_send()) return;
			hivefirm.medoc.transfer(items, { send: cint(prefs.send), open: !!prefs.open }).then((s) => s && reload());
		});
		$t.find(".medoc-status").on("click", () => refresh_statuses(picked().length ? picked() : rows));
		$t.find(".medoc-show").on("click", () => {
			const r = picked()[0];
			if (!r) return frappe.msgprint(__("Позначте документ"));
			if (!r.transferred_at) return frappe.msgprint(__("Документ ще не передано в M.E.Doc"));
			hivefirm.medoc.connector("/v1/show", { id: r.medoc_id }).then((a) => {
				if (!a.ok) a.error === "no_connector" ? hivefirm.medoc.no_connector([]) : frappe.msgprint(esc(a.message));
			});
		});
		$t.find(".medoc-xml").on("click", () => {
			const items = picked().map((r) => ({ doctype: r.doctype, name: r.name }));
			if (!items.length) return frappe.msgprint(__("Позначте документи"));
			hivefirm.medoc.export_package(items, 0);
		});
	}

	function confirm_send() {
		return window.confirm(cint(prefs.send) === 1
			? __("Документи буде підготовлено для відправки в ДПС. Підписи потрібно накласти в M.E.Doc. Продовжити?")
			: __("Документи буде підготовлено для відправки Контрагенту. Підписи потрібно накласти в M.E.Doc. Продовжити?"));
	}

	function refresh_statuses(rows) {
		const ids = rows.filter((r) => r.transferred_at).map((r) => r.medoc_id);
		if (!ids.length) return frappe.msgprint(__("Серед вибраних немає документів, переданих у M.E.Doc"));
		return hivefirm.medoc.connector("/v1/status", { ids }, 120000).then((a) => {
			if (!a.ok) return a.error === "no_connector" ? hivefirm.medoc.no_connector([]) : frappe.msgprint(esc(a.message));
			return frappe.xcall(DOCKING + "save_statuses", { statuses: a.statuses || {} }).then(() => {
				frappe.show_alert({ message: __("Статуси оновлено"), indicator: "green" });
				reload();
			});
		});
	}

	// ---------------------------------------------------------------- «Звітність»
	function render_reports() {
		const $t = $root.find(".medoc-tab[data-tab=reports]");
		const rows = state.reports;
		$t.html(`
			<div class="alert alert-info small" style="margin-bottom: 8px;">${__("Звіти поки передаються в M.E.Doc файлом: «Зберегти XML», потім у M.E.Doc «Файл → Імпорт». Передача звітів через конектор — наступний етап.")}</div>
			<div class="medoc-toolbar" style="display: flex; gap: 6px; margin-bottom: 6px;">
				<button class="btn btn-primary btn-sm medoc-xml">${__("Зберегти XML")}</button>
				<button class="btn btn-default btn-sm medoc-all">${__("Виділити все")}</button>
				<button class="btn btn-default btn-sm medoc-none">${__("Зняти все")}</button>
			</div>
			<table class="table table-bordered table-condensed table-hover"><thead><tr>
				<th style="width: 28px;"></th><th>${__("Період звіту")}</th><th>${__("Код звіту")}</th><th>${__("Назва")}</th>
				<th>${__("Стан звіту")}</th><th>${__("Вивантажено")}</th></tr></thead>
			<tbody>${rows.length ? rows.map((r, i) => `<tr>
				<td><input type="checkbox" class="medoc-check" data-i="${i}" ${state.checked_reports.has(key(r)) ? "checked" : ""}></td>
				<td>${esc(frappe.datetime.str_to_user(r.period_from))} — ${esc(frappe.datetime.str_to_user(r.period_to))}</td>
				<td>${esc(r.code)}</td>
				<td><a href="/app/regulated-report/${encodeURIComponent(r.name)}">${esc(r.title)}</a></td>
				<td>${esc(__(r.report_status || ""))}</td>
				<td>${r.exported_at ? esc(frappe.datetime.str_to_user(r.exported_at)) : ""}</td></tr>`).join("")
				: `<tr><td colspan="6" class="text-muted text-center">${__("За період звітів немає")}</td></tr>`}</tbody></table>`);
		$t.find(".medoc-check").on("change", (e) => {
			const r = rows[$(e.target).data("i")];
			e.target.checked ? state.checked_reports.add(key(r)) : state.checked_reports.delete(key(r));
		});
		$t.find(".medoc-all").on("click", () => { state.checked_reports = new Set(rows.map(key)); render_reports(); });
		$t.find(".medoc-none").on("click", () => { state.checked_reports = new Set(); render_reports(); });
		$t.find(".medoc-xml").on("click", () => {
			const items = rows.filter((r) => state.checked_reports.has(key(r))).map((r) => ({ doctype: r.doctype, name: r.name }));
			if (!items.length) return frappe.msgprint(__("Позначте звіти"));
			hivefirm.medoc.export_package(items, 0).then(() => reload());
		});
	}

	// ---------------------------------------------------------------- «Первинні документи»
	function render_primary() {
		$root.find(".medoc-tab[data-tab=primary]").html(`<div class="alert alert-info small" style="margin-top: 12px;">
			${__("Передача первинних документів (видаткові накладні, акти, рахунки, акти звірки, повернення, ТТН) у M.E.Doc — наступний етап. Податкові накладні та розрахунки коригування — на вкладці «Податкові документи».")}</div>`);
	}

	// ---------------------------------------------------------------- «Налаштування»
	function render_settings() {
		const s = state.settings;
		const $t = $root.find(".medoc-tab[data-tab=settings]");
		$t.html(`<div style="max-width: 760px; padding-top: 12px;">
			<h5>${__("Налаштування M.E.Doc")}</h5>
			<p>${__("HiveFirm Конектор — невелика програма на комп'ютері, де встановлено M.E.Doc. Сайт передає їй документи, а вона — у M.E.Doc (так само, як «Медова стиковка» з 1С).")}</p>
			<p>${__("Завантажити конектор:")} <a href="${esc((s.downloads || {}).x64)}" download style="color: var(--blue-500); text-decoration: underline;">hivefirm-medoc.exe</a>
				&nbsp;·&nbsp; ${__("для 32-розрядного M.E.Doc:")} <a href="${esc((s.downloads || {}).x86)}" download style="color: var(--blue-500); text-decoration: underline;">hivefirm-medoc-32.exe</a></p>
			<p class="small text-muted">${__("Запустіть один раз: програма встановиться в профіль користувача Windows (права адміністратора не потрібні) і запускатиметься разом з Windows. Журнал — %LOCALAPPDATA%\\HiveFirm\\Medoc\\connector.log.")}</p>
			<p><button class="btn btn-default btn-sm medoc-check-conn">${__("Перевірити підключення")}</button></p>
			<h5 style="margin-top: 18px;">${__("Передача документів")}</h5>
			${bottom_panel("settings")}
			<p class="small text-muted" style="margin-top: 10px;">${__("Документ, переданий повторно, оновлюється в M.E.Doc (той самий ідентифікатор), а не дублюється. Підприємство, відкрите в M.E.Doc, має відповідати організації документа (ЄДРПОУ).")}</p>
			<p class="small text-muted">${__("Для передачі в M.E.Doc має бути підключено можливість «Інтеграція» — та сама умова, що й для «Медової стиковки» з 1С.")}</p>
		</div>`);
		$t.find(`input[name=send-settings][value=${cint(prefs.send)}]`).prop("checked", true);
		$t.find(".medoc-open").prop("checked", !!prefs.open);
		$t.find("input[name=send-settings]").on("change", (e) => { prefs.send = cint(e.target.value); save_prefs(); });
		$t.find(".medoc-open").on("change", (e) => { prefs.open = e.target.checked ? 1 : 0; save_prefs(); });
		$t.find(".medoc-check-conn").on("click", () => check_connector().then(() => frappe.show_alert(
			state.info ? { message: __("Конектор працює"), indicator: "green" } : { message: __("Конектор не відповідає"), indicator: "red" })));
	}

	function show_help() {
		frappe.msgprint({
			title: __("Медове стикування"),
			message: `<ol>
				<li>${__("Запустіть M.E.Doc і відкрийте в ньому підприємство.")}</li>
				<li>${__("Виберіть організацію і період, натисніть «Вивести список».")}</li>
				<li>${__("Позначте документи і натисніть «Передати в M.E.Doc».")}</li>
				<li>${__("Підпишіть і відправте документи в M.E.Doc (або виберіть «Підготувати до відправки…»).")}</li>
				<li>${__("«Оновити статус в ЄРПН» підтягне статуси відправки і реєстрації з M.E.Doc.")}</li></ol>`,
		});
	}

	frappe.xcall(DOCKING + "settings").then((s) => {
		state.settings = s || {};
		org.set_value(s.organization);
		from.set_value(s.date_from);
		to.set_value(s.date_to);
		setTimeout(() => show_tab(prefs.tab || "tax"), 100);
	});
};

frappe.pages["medoc-docking"] = frappe.pages["medoc-docking"] || {};
frappe.pages["medoc-docking"].on_page_load = init_medoc_docking;
frappe.pages["medoc_docking"] = frappe.pages["medoc_docking"] || {};
frappe.pages["medoc_docking"].on_page_load = init_medoc_docking;
