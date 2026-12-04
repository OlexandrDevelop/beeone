// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Медове стикування» (docs/звітність/медове-стикування.md): «Медова стиковка» of 1С in HiveFirm. The state of
// HiveFirm Конектор and of M.E.Doc; the tabs «Первинні документи», «Податкові документи», «Звітність»,
// «Налаштування»; the organization, the period, the counterparty and the kind; the table with the marks, the sums and
// the statuses of M.E.Doc; «Передати в M.E.Doc» (beeone_app.medoc.transfer: the transfer window, the forms of the
// reports learned on the way), «Оновити статуси», «Відкрити в M.E.Doc», «Зберегти XML».
frappe.provide("beeone_app.medoc_docking");

const DOCKING = "beeone_app.tax_reporting.medoc_docking.";
const PRIMARY = "beeone_app.tax_reporting.medoc_primary.";
const INCOMING = "beeone_app.tax_reporting.medoc_incoming.";
const PREFS = "beeone_medoc_docking";

const ICONS = {
	primary: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/></svg>',
	tax: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 2v20l3-2 3 2 3-2 3 2 3-2 1 .7V2l-1 .7-3-2-3 2-3-2-3 2-3-2z"/><path d="M9 8h6M9 12h6M9 16h3"/></svg>',
	reports: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/></svg>',
	incoming: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.1zM12 3v7M9 7l3 3 3-3"/></svg>',
	settings: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
	plug: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0zM12 18v4"/></svg>',
	check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
	alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>',
	send: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 2 11 13M22 2l-7 20-4-9-9-4z"/></svg>',
	refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/></svg>',
	open: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>',
	file: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/></svg>',
	play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M7 4v16l13-8z"/></svg>',
	search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
	info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>',
	empty: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.1z"/></svg>',
	honey: '<svg viewBox="0 0 52 52"><defs><linearGradient id="mdg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffd54a"/><stop offset="1" stop-color="#f2a100"/></linearGradient></defs><path d="M26 3 46 14.5v23L26 49 6 37.5v-23z" fill="url(#mdg)"/><path d="M26 13.5 36.5 19.5v12L26 37.5 15.5 31.5v-12z" fill="none" stroke="#fff" stroke-width="2.4" opacity=".9"/><path d="M21 25.5h10M26 20.5v10" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/></svg>',
};

// GetSendSTTByExDocID / GetDocStatus → the colour of the pill
const SEND_TONE = { 0: "info", 1: "warn", 2: "warn", 3: "warn", 4: "info", 6: "info", 9: "ok", 10: "bad", 11: "bad", 12: "warn", 13: "",
	14: "info", 15: "info", 16: "bad", 17: "warn", 19: "info", 20: "ok", 32: "bad" };
const ERPN_TONE = { 4: "info", 6: "info", 9: "ok", 10: "bad", 110: "bad", 111: "ok", 112: "bad", 113: "warn" };
const TYPE_COLOR = { "Tax Invoice": "#2563eb", "Tax Invoice Adjustment": "#7c3aed", "Regulated Report": "#0f766e",
	"Sales Shipment": "#0891b2", "Service Act": "#ca8a04", "Sales Invoice for Payment": "#db2777", "Reconciliation Act": "#4f46e5", "Supplier Return": "#ea580c",
	"Customer Return": "#dc2626" };

beeone_app.medoc_docking.period = function (kind) {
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
		case "month": return [ymd(new Date(y, m, 1)), ymd(new Date(y, m + 1, 0))];
		case "last_month": return [ymd(new Date(y, m - 1, 1)), ymd(new Date(y, m, 0))];
		case "quarter": return [ymd(new Date(y, Math.floor(m / 3) * 3, 1)), ymd(new Date(y, Math.floor(m / 3) * 3 + 3, 0))];
		case "year": return [ymd(new Date(y, 0, 1)), ymd(new Date(y, 11, 31))];
	}
	return null;
};

const init_medoc_docking = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Медове стикування"), single_column: true });
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const money = (v) => format_number(v || 0, null, 2);
	const date = (v) => (v ? frappe.datetime.str_to_user(String(v).slice(0, 10)) : "");
	const key = (r) => `${r.doctype}\u0001${r.name}`;
	const prefs = Object.assign({ send: 0, open: 1, tab: "tax", quick: "last_month", create_parties: 1, create_items: 1 }, JSON.parse(localStorage.getItem(PREFS) || "{}"));
	const save_prefs = () => localStorage.setItem(PREFS, JSON.stringify(prefs));
	const state = { settings: {}, info: null, rows: { primary: [], tax: [], reports: [], incoming: [] }, loaded: {}, checked: new Set(),
		view: "all", search: "", sort: null, loading: false };

	$(page.body).html(`<div class="md">
		<div class="md-hero">
			<div class="md-brand"><div class="md-logo">${ICONS.honey}</div>
				<div><h2>${__("Медове стикування")}</h2><p>${__("Документи HiveFirm у M.E.Doc в один клік — як «Медова стиковка» з 1С")}</p></div></div>
			<div class="md-conn"><div class="md-conn-dot md-pulse">${ICONS.plug}</div>
				<div class="md-conn-text"><div class="md-conn-title">${__("Перевіряю конектор…")}</div><div class="md-conn-sub">&nbsp;</div></div>
				<div class="md-conn-acts">
					<button class="md-btn md-launch" title="${__("Запустити M.E.Doc на цьому комп'ютері")}">${ICONS.play}<span>${__("Запуск M.E.Doc")}</span></button>
					<button class="md-btn ghost md-recheck" title="${__("Перевірити ще раз")}">${ICONS.refresh}</button>
				</div></div>
		</div>
		<div class="md-tabs">
			${["primary", "tax", "reports", "incoming", "settings"].map((t) => `<button class="md-tab" data-tab="${t}">${ICONS[t]}<span>${{
				primary: __("Первинні документи"), tax: __("Податкові документи"), reports: __("Звітність"), incoming: __("Вхідні документи"), settings: __("Налаштування") }[t]}</span>${
				t !== "settings" ? `<span class="md-count" data-count="${t}"></span>` : ""}</button>`).join("")}
		</div>
		<div class="md-filters"></div>
		<div class="md-body"></div>
	</div>`);
	const $md = $(page.body).find(".md");
	const $filters = $md.find(".md-filters");
	const $body = $md.find(".md-body");

	// ---------------------------------------------------------------- the filters
	const field = (label, df, width) => {
		const $w = $(`<div class="md-f" style="width: ${width}px;"><label>${label}</label></div>`).appendTo($filters);
		const c = frappe.ui.form.make_control({ df: { ...df, label: "" }, parent: $w, render_input: true });
		c.refresh();
		return c;
	};
	const org = field(__("Організація"), { fieldname: "organization", fieldtype: "Link", options: "Organization",
		change: () => { check_connector(); reload(); } }, 200);
	const $quick = $(`<div class="md-f"><label>${__("Період")}</label><div class="md-chips">${[
		["today", __("Сьогодні")], ["week", __("Тиждень")], ["month", __("Місяць")], ["last_month", __("Мин. місяць")],
		["quarter", __("Квартал")], ["year", __("Рік")]].map(([k, l]) => `<button class="md-chip" data-q="${k}">${l}</button>`).join("")}</div></div>`)
		.appendTo($filters);
	const $range = $('<div class="md-range"></div>').appendTo($filters);
	const from = frappe.ui.form.make_control({ df: { fieldname: "date_from", fieldtype: "Date", change: () => custom_dates() },
		parent: $('<div class="md-f"><label>' + __("З") + "</label></div>").appendTo($range), render_input: true });
	const to = frappe.ui.form.make_control({ df: { fieldname: "date_to", fieldtype: "Date", change: () => custom_dates() },
		parent: $('<div class="md-f"><label>' + __("По") + "</label></div>").appendTo($range), render_input: true });
	from.refresh(); to.refresh();
	const party = field(__("Контрагент"), { fieldname: "counterparty", fieldtype: "Link", options: "Counterparty", change: () => reload() }, 180);
	const kind = field(__("Вид"), { fieldname: "kind", fieldtype: "Select", options: [{ value: "", label: __("Усі") }], change: () => reload() }, 160);
	const ready = field(__("Звіти"), { fieldname: "ready_only", fieldtype: "Select", options: [
		{ value: "1", label: __("Лише готові до подання") }, { value: "0", label: __("Усі, крім чернеток") }], change: () => reload() }, 200);

	let quiet = false;
	function set_quick(q) {
		const range = beeone_app.medoc_docking.period(q);
		if (!range) return;
		prefs.quick = q; save_prefs();
		$quick.find(".md-chip").removeClass("on").filter(`[data-q=${q}]`).addClass("on");
		quiet = true;
		Promise.all([from.set_value(range[0]), to.set_value(range[1])]).then(() => { quiet = false; reload(); });
	}
	function custom_dates() {
		if (quiet) return;
		$quick.find(".md-chip").removeClass("on");
		prefs.quick = ""; save_prefs();
		reload();
	}
	$quick.on("click", ".md-chip", (e) => set_quick($(e.currentTarget).data("q")));

	const KINDS = {
		primary: () => [{ value: "", label: __("Усі первинні") }, ...Object.entries(state.settings.primary_kinds || {}).map(([v, l]) => ({ value: v, label: __(l) }))],
		tax: () => [{ value: "", label: __("ПН і РК") }, { value: "invoices", label: __("Податкові накладні") }, { value: "adjustments", label: __("Розрахунки коригування") }],
	};

	// ---------------------------------------------------------------- the tabs
	function show_tab(tab) {
		prefs.tab = tab; save_prefs();
		state.checked = new Set(); state.view = "all"; state.sort = null;
		$md.find(".md-tab").removeClass("on").filter(`[data-tab=${tab}]`).addClass("on");
		const lists = tab !== "settings";
		$filters.toggle(lists);
		$(party.wrapper).closest(".md-f").toggle(tab === "primary" || tab === "tax");
		$(kind.wrapper).closest(".md-f").toggle(tab === "primary" || tab === "tax");
		$(ready.wrapper).closest(".md-f").toggle(tab === "reports");
		if (KINDS[tab]) { kind.df.options = KINDS[tab](); kind.refresh(); kind.set_value(""); }
		if (tab === "settings") return render_settings();
		render();
		reload();
	}
	$md.find(".md-tabs").on("click", ".md-tab", (e) => show_tab($(e.currentTarget).data("tab")));

	// ---------------------------------------------------------------- the connector
	function check_connector() {
		const $c = $md.find(".md-conn");
		return beeone_app.medoc.connector("/v1/info", undefined, 5000).then((info) => {
			state.info = info.ok ? info : null;
			beeone_app.medoc.info = state.info;
			const ours = (state.settings.organizations || {})[org.get_value()] || {};
			const strip = (v) => String(v || "").replace(/^0+/, "");
			let tone = "bad", title, sub;
			if (!info.ok) {
				title = __("Конектор не відповідає");
				sub = `<a class="md-link md-install" href="#">${__("Встановити або дозволити доступ")}</a>`;
			} else if (!info.running) {
				tone = "warn";
				title = __("Конектор {0} · M.E.Doc не запущено", [esc(info.connector)]);
				sub = __("Запустіть M.E.Doc і відкрийте підприємство");
			} else if (ours.edrpou && info.edrpou && strip(ours.edrpou) !== strip(info.edrpou)) {
				tone = "warn";
				title = __("M.E.Doc {0} · інше підприємство", [esc(info.medoc)]);
				sub = `<span class="bad">${__("Відкрито ЄДРПОУ {0}, а організація — {1}", [esc(info.edrpou), esc(ours.edrpou)])}</span>`;
			} else {
				tone = "ok";
				title = __("Підключено · M.E.Doc {0}", [esc(info.medoc)]);
				sub = __("Конектор {0} · підприємство ЄДРПОУ {1}{2}", [esc(info.connector), esc(info.edrpou),
					info.dept ? ", " + __("філія") + " " + esc(info.dept) : ""]) + (info.busy ? " · " + __("зайнятий передачею") : "");
			}
			$c.removeClass("ok warn bad").addClass(tone);
			$c.find(".md-conn-dot").removeClass("md-pulse").html(tone === "ok" ? ICONS.check : tone === "warn" ? ICONS.alert : ICONS.plug);
			$c.find(".md-conn-title").html(title);
			$c.find(".md-conn-sub").html(sub);
			$c.find(".md-install").on("click", (e) => { e.preventDefault(); beeone_app.medoc.no_connector([]); });
		});
	}
	$md.find(".md-recheck").on("click", () => check_connector());
	$md.find(".md-launch").on("click", () => beeone_app.medoc.connector("/v1/launch", {}).then((r) => {
		if (!r.ok) return r.error === "no_connector" ? beeone_app.medoc.no_connector([]) : frappe.msgprint(esc(r.message));
		frappe.show_alert({ message: __("M.E.Doc запускається…"), indicator: "blue" });
		setTimeout(check_connector, 8000);
	}));

	// ---------------------------------------------------------------- the data
	function args() {
		return { organization: org.get_value(), date_from: from.get_value(), date_to: to.get_value() };
	}
	function reload() {
		const tab = prefs.tab;
		if (tab === "settings" || !org.get_value() || !from.get_value() || !to.get_value()) return;
		state.loading = true;
		render();
		let call;
		if (tab === "tax") call = frappe.xcall(DOCKING + "tax_documents", { ...args(), kind: kind.get_value() || null, counterparty: party.get_value() || null });
		else if (tab === "reports") call = frappe.xcall(DOCKING + "reports", { ...args(), ready_only: cint(ready.get_value() || 1) });
		else if (tab === "incoming") call = load_incoming();
		else call = frappe.xcall(PRIMARY + "documents", { ...args(), kind: kind.get_value() || null, counterparty: party.get_value() || null });
		return call.then((r) => {
			if (prefs.tab !== tab) return;
			state.rows[tab] = r.rows || [];
			state.loading = false;
			state.checked = new Set([...state.checked].filter((k) => state.rows[tab].some((row) => key(row) === k)));
			$md.find(`[data-count=${tab}]`).text(state.rows[tab].length);
			render();
		}, () => { state.loading = false; render(); });
	}

	// ---------------------------------------------------------------- the table
	const COLUMNS = {
		tax: [
			{ id: "type", title: __("Вид"), html: (r) => `<span class="md-type" style="--c: ${TYPE_COLOR[r.doctype]}"><i></i>${esc(r.doctype === "Tax Invoice" ? __("ПН") : __("РК"))}</span>` },
			{ id: "number", title: __("№"), cls: "num", html: (r) => link(r, r.number || r.name) },
			{ id: "date", title: __("Дата"), html: (r) => esc(date(r.date)) },
			{ id: "party", title: __("Контрагент"), cls: "party", html: (r) => `${esc(r.party)}${r.tin ? `<div class="sub">${__("ІПН")} ${esc(r.tin)}</div>` : ""}` },
			{ id: "base", title: __("Без ПДВ"), cls: "r", html: (r) => money(r.base) },
			{ id: "vat", title: __("ПДВ"), cls: "r", html: (r) => money(r.vat) },
			{ id: "total", title: __("Всього"), cls: "r", html: (r) => `<b>${money(r.total)}</b>` },
			{ id: "status", title: __("M.E.Doc"), html: (r) => medoc_pill(r) },
			{ id: "erpn", title: __("ЄРПН"), html: (r) => erpn_pill(r) },
		],
		reports: [
			{ id: "title", title: __("Звіт"), html: (r) => `<span class="md-type" style="--c: ${TYPE_COLOR[r.doctype]}"><i></i>${link(r, r.title)}</span><div class="sub">${esc(r.code)}${r.report_type ? " · " + esc(__(r.report_type)) : ""}</div>` },
			{ id: "period_to", title: __("Період"), html: (r) => `${esc(date(r.period_from))} — ${esc(date(r.period_to))}` },
			{ id: "report_status", title: __("Стан звіту"), html: (r) => `<span class="md-pill ${["accepted", "checked", "signed", "sent"].includes(r.report_status) ? "ok" : r.report_status === "rejected" ? "bad" : ""}">${esc(__(r.report_status || ""))}</span>` },
			{ id: "status", title: __("M.E.Doc"), html: (r) => medoc_pill(r) },
			{ id: "exported_at", title: __("XML"), html: (r) => (r.exported_at ? `<span class="sub">${esc(date(r.exported_at))}</span>` : "") },
		],
		primary: [
			{ id: "type", title: __("Вид"), html: (r) => `<span class="md-type" style="--c: ${TYPE_COLOR[r.doctype] || "#64748b"}"><i></i>${esc(__(r.type || r.doctype))}</span>` },
			{ id: "number", title: __("№"), cls: "num", html: (r) => link(r, r.number || r.name) },
			{ id: "date", title: __("Дата"), html: (r) => esc(date(r.date)) },
			{ id: "party", title: __("Контрагент"), cls: "party", html: (r) => `${esc(r.party)}${r.edrpou ? `<div class="sub">${__("ЄДРПОУ")} ${esc(r.edrpou)}</div>` : ""}` },
			{ id: "total", title: __("Сума"), cls: "r", html: (r) => `<b>${money(r.total)}</b>` },
			{ id: "status", title: __("M.E.Doc"), html: (r) => medoc_pill(r) },
		],
	};
	const link = (r, text) => `<a href="/app/${frappe.router.slug(r.doctype)}/${encodeURIComponent(r.name)}">${esc(text)}</a>`;
	function medoc_pill(r) {
		if (!r.transferred_at) return `<span class="md-pill none">${__("Не передано")}</span>`;
		const tone = r.doc_status === 3 ? "bad" : SEND_TONE[r.send_status] ?? "info";
		return `<span class="md-pill ${tone}" title="${esc(__("Передано {0}", [frappe.datetime.str_to_user(r.transferred_at)]))}">${esc(r.status || __("Передано"))}</span>`;
	}
	function erpn_pill(r) {
		if (r.erpn) return `<span class="md-pill ${ERPN_TONE[r.send_status] || "info"}">${esc(r.erpn)}</span>`;
		if (r.erpn_status === "registered") return `<span class="md-pill ok">${__("Зареєстровано")}</span>`;
		return '<span class="sub">—</span>';
	}

	// ---------------------------------------------------------------- «Вхідні документи»: M.E.Doc → HiveFirm
	function load_incoming() {
		state.incoming_error = null;
		return beeone_app.medoc.connector("/v1/incoming", { date_from: from.get_value(), date_to: to.get_value(), doc_type: -1, move: -1 }, 120000)
			.then((a) => {
				if (!a.ok) {
					state.incoming_error = a;
					return { rows: [] };
				}
				return frappe.xcall(INCOMING + "incoming_list", { organization: org.get_value(), rows: a.rows || [] }).then((r) => ({
					rows: (r.rows || []).map((x) => ({ ...x, doctype: "M.E.Doc", name: String(x.card_code) })) }));
			});
	}
	const KIND_COLOR = { "ПН": "#2563eb", "РК": "#7c3aed", "Накладна": "#0891b2", "Акт": "#ca8a04", "Рахунок": "#db2777", "Інший": "#64748b" };
	COLUMNS.incoming = [
		{ id: "kind", title: __("Вид"), html: (r) => `<span class="md-type" style="--c: ${KIND_COLOR[r.kind] || "#64748b"}"><i></i>${esc(__(r.kind))}</span><div class="sub">${esc(r.char_code || "")}</div>` },
		{ id: "number", title: __("№"), cls: "num", html: (r) => `<b>${esc(r.number)}</b>` },
		{ id: "date", title: __("Дата"), html: (r) => esc(date(r.date)) },
		{ id: "party", title: __("Постачальник"), cls: "party", html: (r) => `${esc(r.party || __("невідомий контрагент"))}${r.edrpou ? `<div class="sub">${__("ЄДРПОУ")} ${esc(r.edrpou)}</div>` : ""}` },
		{ id: "vat", title: __("ПДВ"), cls: "r", html: (r) => (r.vat != null ? money(r.vat) : "") },
		{ id: "total", title: __("Сума"), cls: "r", html: (r) => (r.total != null ? `<b>${money(r.total)}</b>` : "") },
		{ id: "status_text", title: __("M.E.Doc"), html: (r) => (r.status_text ? `<span class="md-pill info">${esc(r.status_text)}</span>` : "") },
		{ id: "imported", title: __("HiveFirm"), html: (r) => r.imported
			? `<a class="md-pill ok" href="/app/${frappe.router.slug(r.imported.doctype)}/${encodeURIComponent(r.imported.name)}">${esc(__(r.imported.doctype))} ${esc(r.imported.name)}</a>`
			: r.importable ? `<span class="md-pill none">${__("Не завантажено")}</span>` : `<span class="md-pill" title="${esc(r.reason || "")}">${__("Лише в M.E.Doc")}</span>` },
	];

	function render_incoming() {
		const all = state.rows.incoming || [];
		const rows = visible();
		const cols = COLUMNS.incoming;
		const checked = all.filter((r) => state.checked.has(key(r)));
		const imported = all.filter((r) => r.imported).length;
		const ready = all.filter((r) => r.importable && !r.imported).length;
		const sum = (list, f) => list.reduce((x, r) => x + (r[f] || 0), 0);
		const err = state.incoming_error;
		$body.html(`<div class="md-note">${ICONS.info}<div>${__("Документи, що надійшли вам у M.E.Doc від постачальників (ПН, РК, накладні, акти, рахунки), завантажуються в HiveFirm чернетками: перевірте і проведіть. Контрагентів і номенклатуру, яких немає, HiveFirm може створити сам.")}</div></div>
			${err ? `<div class="md-note honey">${ICONS.alert}<div>${err.error === "no_connector" ? __("Конектор не відповідає: вхідні документи читаються з M.E.Doc на цьому комп'ютері.") : esc(err.message || err.error)}</div></div>` : ""}
			<div class="md-kpis">
				<div class="md-kpi"><div class="l">${__("Вхідних за період")}</div><div class="v">${all.length}</div><div class="s">${esc(date(from.get_value()))} — ${esc(date(to.get_value()))}</div></div>
				<div class="md-kpi acc"><div class="l">${__("Обрано")}</div><div class="v">${checked.length}</div><div class="s">${__("на суму {0}", [money(sum(checked, "total"))])}</div></div>
				<div class="md-kpi honey"><div class="l">${__("Можна завантажити")}</div><div class="v">${ready}</div><div class="s">${__("ще не в HiveFirm")}</div></div>
				<div class="md-kpi ok"><div class="l">${__("Уже в HiveFirm")}</div><div class="v">${imported}</div><div class="s">${__("чернетки або проведені")}</div></div>
			</div>
			<div class="md-toolbar">
				<div class="md-seg">${[["all", __("Усі"), all.length], ["new", __("Не завантажені"), ready], ["sent", __("Завантажені"), imported]]
					.map(([v, l, n]) => `<button data-view="${v}" class="${state.view === v ? "on" : ""}">${l}<span class="md-count">${n}</span></button>`).join("")}</div>
				<div class="md-search">${ICONS.search}<input type="search" value="${esc(state.search)}" placeholder="${__("Пошук: номер, постачальник, ЄДРПОУ…")}"></div>
				<span class="sp"></span>
				<button class="md-btn md-reload">${ICONS.refresh}${__("Прочитати з M.E.Doc")}</button>
			</div>
			<div class="md-card"><div class="md-scroll"><table class="md-t">
				<thead><tr><th class="ck nosort"><input type="checkbox" class="md-all"></th>${cols.map((c) => `<th class="${c.cls || ""}" data-sort="${c.id}">${c.title}</th>`).join("")}</tr></thead>
				<tbody>${state.loading ? [1, 2, 3, 4].map(() => `<tr><td class="ck"></td>${cols.map(() => '<td><div class="md-skel"></div></td>').join("")}</tr>`).join("")
					: rows.length ? rows.map((r, i) => `<tr data-i="${i}" class="${state.checked.has(key(r)) ? "sel" : ""}">
						<td class="ck"><input type="checkbox" data-i="${i}" ${state.checked.has(key(r)) ? "checked" : ""} ${r.importable && !r.imported ? "" : "disabled"}></td>
						${cols.map((c) => `<td class="${c.cls || ""}">${c.html(r)}</td>`).join("")}</tr>`).join("")
					: `<tr><td colspan="${cols.length + 1}"><div class="md-empty">${ICONS.empty}<b>${__("Вхідних документів немає")}</b>${__("Виберіть інший період або перевірте конектор")}</div></td></tr>`}</tbody>
			</table></div></div>
			<div class="md-actionbar">
				<div class="md-sum">${__("Обрано")} <b>${checked.length}</b> · ${__("на суму")} <b>${money(sum(checked, "total"))}</b></div>
				<span class="sp"></span>
				<div class="md-after">
					<label class="md-switch"><input type="checkbox" class="md-cp" ${prefs.create_parties ? "checked" : ""}><i></i>${__("Створювати контрагентів")}</label>
					<label class="md-switch"><input type="checkbox" class="md-ci" ${prefs.create_items ? "checked" : ""}><i></i>${__("Створювати номенклатуру")}</label>
				</div>
				<button class="md-btn primary md-import" ${checked.length ? "" : "disabled"}>${ICONS.file}${checked.length ? __("Завантажити в HiveFirm ({0})", [checked.length]) : __("Завантажити в HiveFirm")}</button>
			</div>`);
		const $t = $body.find(".md-t");
		const toggle = (r) => {
			if (!r || !r.importable || r.imported) return;
			state.checked.has(key(r)) ? state.checked.delete(key(r)) : state.checked.add(key(r));
			render();
		};
		$t.on("change", "tbody input[type=checkbox]", (e) => toggle(rows[$(e.target).data("i")]));
		$t.on("click", "tbody tr", (e) => { if (!$(e.target).closest("a, input").length) toggle(rows[$(e.currentTarget).data("i")]); });
		$t.find(".md-all").on("change", (e) => {
			rows.filter((r) => r.importable && !r.imported).forEach((r) => (e.target.checked ? state.checked.add(key(r)) : state.checked.delete(key(r))));
			render();
		});
		$t.find("th[data-sort]").on("click", (e) => {
			const id = $(e.currentTarget).data("sort");
			state.sort = state.sort && state.sort.id === id ? { id, dir: -state.sort.dir } : { id, dir: 1 };
			render();
		});
		$body.find(".md-toolbar .md-seg").on("click", "button", (e) => { state.view = $(e.currentTarget).data("view"); render(); });
		const $q = $body.find(".md-search input");
		if (state.focus_search) { $q.trigger("focus"); $q[0].setSelectionRange(state.search.length, state.search.length); }
		$q.on("input", frappe.utils.debounce((e) => { state.search = e.target.value.trim().toLowerCase(); state.focus_search = true; render(); state.focus_search = false; }, 200));
		$body.find(".md-reload").on("click", () => reload());
		$body.find(".md-cp").on("change", (e) => { prefs.create_parties = e.target.checked ? 1 : 0; save_prefs(); });
		$body.find(".md-ci").on("change", (e) => { prefs.create_items = e.target.checked ? 1 : 0; save_prefs(); });
		$body.find(".md-import").on("click", () => import_incoming(all.filter((r) => state.checked.has(key(r)))));
	}

	// one document at a time: /v1/read in M.E.Doc → import_documents in HiveFirm, in the transfer window
	function import_incoming(rows) {
		if (!rows.length) return;
		const titles = rows.map((r) => `${__(r.kind)} № ${r.number} · ${r.party || r.edrpou || ""}`);
		const ui = beeone_app.medoc.progress(rows, titles);
		ui.dialog.set_title(__("Завантаження з M.E.Doc"));
		let done = 0, failed = 0;
		ui.bar(0, rows.length);
		return rows.reduce((chain, r, i) => chain.then(() => {
			ui.set(i, "busy", __("читаю з M.E.Doc…"));
			ui.text(__("Завантажую {0} з {1}…", [i + 1, rows.length]));
			return beeone_app.medoc.connector("/v1/read", { card_code: cint(r.card_code) }, 120000).then((data) => {
				if (!data.ok) throw new Error(data.message || data.error);
				ui.set(i, "busy", __("створюю в HiveFirm…"));
				return frappe.xcall(INCOMING + "import_documents", { organization: org.get_value(),
					documents: [{ card_code: r.card_code, row: r.row || r, data }],
					create_counterparties: prefs.create_parties ? 1 : 0, create_items: prefs.create_items ? 1 : 0 });
			}).then((res) => {
				const x = ((res || {}).results || [])[0] || {};
				if (x.ok) ui.set(i, "ok", __("створено {0} {1}", [__(x.doctype), x.name]));
				else { failed++; ui.set(i, "err", x.message || __("не вдалося")); }
			}, (e) => { failed++; ui.set(i, "err", e.message || String(e)); })
				.then(() => ui.bar(++done, rows.length));
		}), Promise.resolve()).then(() => {
			ui.finish(failed ? __("Завантажено {0} з {1}; з помилками: {2}", [rows.length - failed, rows.length, failed])
				: __("Усі документи завантажено в HiveFirm чернетками ({0})", [rows.length]), !failed);
			state.checked = new Set();
			reload();
		});
	}

	function visible() {
		let rows = state.rows[prefs.tab] || [];
		const incoming = prefs.tab === "incoming";
		if (state.view === "new") rows = rows.filter((r) => (incoming ? r.importable && !r.imported : !r.transferred_at));
		if (state.view === "sent") rows = rows.filter((r) => (incoming ? r.imported : r.transferred_at));
		if (state.view === "attention") rows = rows.filter((r) => r.doc_status === 3 || [10, 11, 16, 32].includes(r.send_status));
		if (state.search) rows = rows.filter((r) => [r.number, r.party, r.tin, r.edrpou, r.title, r.code, r.name]
			.some((v) => v && String(v).toLowerCase().includes(state.search)));
		if (state.sort) {
			const { id, dir } = state.sort;
			rows = rows.slice().sort((a, b) => (a[id] > b[id] ? 1 : a[id] < b[id] ? -1 : 0) * dir);
		}
		return rows;
	}

	function render() {
		const tab = prefs.tab;
		if (tab === "settings") return;
		if (tab === "incoming") return render_incoming();
		const all = state.rows[tab] || [];
		const rows = visible();
		const cols = COLUMNS[tab];
		const checked = all.filter((r) => state.checked.has(key(r)));
		const sent = all.filter((r) => r.transferred_at).length;
		const accepted = all.filter((r) => [9, 20].includes(r.send_status) || r.erpn_status === "registered").length;
		const attention = all.filter((r) => r.doc_status === 3 || [10, 11, 16, 32].includes(r.send_status)).length;
		const sum = (list, f) => list.reduce((s, r) => s + (r[f] || 0), 0);
		const note = tab === "primary" && !Object.keys(state.settings.primary_kinds || {}).length
			? `<div class="md-note honey">${ICONS.info}<div>${__("Передача первинних документів у M.E.Doc готується. Податкові документи і звіти вже передаються.")}</div></div>` : "";
		const report_note = tab === "reports"
			? `<div class="md-note">${ICONS.info}<div>${__("Першу передачу кожної форми звіту конектор готує сам: вивчає бланк у M.E.Doc (кілька секунд) і запам'ятовує. Звіт іде разом з додатками.")}</div></div>` : "";
		$body.html(`${note}${report_note}
			<div class="md-kpis">
				<div class="md-kpi"><div class="l">${__("Документів за період")}</div><div class="v">${all.length}</div><div class="s">${esc(date(from.get_value()))} — ${esc(date(to.get_value()))}</div></div>
				<div class="md-kpi acc"><div class="l">${__("Обрано")}</div><div class="v">${checked.length}</div><div class="s">${tab === "reports" ? __("звітів") : __("на суму {0}", [money(sum(checked, "total"))])}</div></div>
				<div class="md-kpi honey"><div class="l">${__("Передано в M.E.Doc")}</div><div class="v">${sent}</div><div class="s">${__("не передано: {0}", [all.length - sent])}</div></div>
				<div class="md-kpi ok"><div class="l">${tab === "tax" ? __("Зареєстровано в ЄРПН") : __("Прийнято")}</div><div class="v">${accepted}</div><div class="s">${__("за даними M.E.Doc")}</div></div>
				<div class="md-kpi ${attention ? "bad" : ""}"><div class="l">${__("Потребують уваги")}</div><div class="v">${attention}</div><div class="s">${__("помилки, відхилені")}</div></div>
			</div>
			<div class="md-toolbar">
				<div class="md-seg">${[["all", __("Усі"), all.length], ["new", __("Не передані"), all.length - sent], ["sent", __("Передані"), sent], ["attention", __("Увага"), attention]]
					.map(([v, l, n]) => `<button data-view="${v}" class="${state.view === v ? "on" : ""}">${l}<span class="md-count">${n}</span></button>`).join("")}</div>
				<div class="md-search">${ICONS.search}<input type="search" value="${esc(state.search)}" placeholder="${__("Пошук: номер, контрагент, ІПН…")}"></div>
				<span class="sp"></span>
				<button class="md-btn md-status">${ICONS.refresh}${__("Оновити статуси")}</button>
				<button class="md-btn md-show">${ICONS.open}${__("Відкрити в M.E.Doc")}</button>
				<button class="md-btn md-xml">${ICONS.file}${__("Зберегти XML")}</button>
			</div>
			<div class="md-card"><div class="md-scroll"><table class="md-t">
				<thead><tr><th class="ck nosort"><input type="checkbox" class="md-all" ${rows.length && rows.every((r) => state.checked.has(key(r))) ? "checked" : ""}></th>
					${cols.map((c) => `<th class="${c.cls || ""}" data-sort="${c.id}">${c.title}${state.sort && state.sort.id === c.id ? `<span class="ar">${state.sort.dir > 0 ? "▲" : "▼"}</span>` : ""}</th>`).join("")}</tr></thead>
				<tbody>${state.loading ? [1, 2, 3, 4, 5].map(() => `<tr><td class="ck"></td>${cols.map(() => '<td><div class="md-skel"></div></td>').join("")}</tr>`).join("")
					: rows.length ? rows.map((r, i) => `<tr data-i="${i}" class="${state.checked.has(key(r)) ? "sel" : ""}">
						<td class="ck"><input type="checkbox" data-i="${i}" ${state.checked.has(key(r)) ? "checked" : ""}></td>
						${cols.map((c) => `<td class="${c.cls || ""}">${c.html(r)}</td>`).join("")}</tr>`).join("")
					: `<tr><td colspan="${cols.length + 1}"><div class="md-empty">${ICONS.empty}<b>${all.length ? __("Нічого не знайдено") : __("За період документів немає")}</b>${
						all.length ? __("Змініть пошук або фільтр") : __("Виберіть інший період або організацію")}</div></td></tr>`}</tbody>
			</table></div></div>
			<div class="md-actionbar">
				<div class="md-sum">${__("Обрано")} <b>${checked.length}</b>${tab === "reports" ? "" : ` · ${__("на суму")} <b>${money(sum(checked, "total"))}</b>`}</div>
				<span class="sp"></span>
				<div class="md-after"><span class="l">${__("Після передачі")}</span>
					<div class="md-seg md-send">${[[0, __("Чернеткою"), __("Лишити в M.E.Doc чернеткою")], [1, __("До ДПС"), __("Підготувати до відправки в ДПС")], [2, __("Контрагенту"), __("Підготувати до відправки контрагенту")]]
						.map(([v, l, t]) => `<button data-send="${v}" title="${t}" class="${cint(prefs.send) === v ? "on" : ""}">${l}</button>`).join("")}</div>
					<label class="md-switch"><input type="checkbox" class="md-open" ${prefs.open ? "checked" : ""}><i></i>${__("Відкрити в M.E.Doc")}</label>
				</div>
				<button class="md-btn primary md-push" ${checked.length ? "" : "disabled"}>${ICONS.send}${checked.length ? __("Передати в M.E.Doc ({0})", [checked.length]) : __("Передати в M.E.Doc")}</button>
			</div>`);

		const $t = $body.find(".md-t");
		$t.on("change", "tbody input[type=checkbox]", (e) => {
			const r = rows[$(e.target).data("i")];
			e.target.checked ? state.checked.add(key(r)) : state.checked.delete(key(r));
			render();
		});
		$t.on("click", "tbody tr", (e) => {
			if ($(e.target).closest("a, input").length) return;
			const r = rows[$(e.currentTarget).data("i")];
			if (!r) return;
			state.checked.has(key(r)) ? state.checked.delete(key(r)) : state.checked.add(key(r));
			render();
		});
		$t.find(".md-all").on("change", (e) => {
			rows.forEach((r) => (e.target.checked ? state.checked.add(key(r)) : state.checked.delete(key(r))));
			render();
		});
		$t.find("th[data-sort]").on("click", (e) => {
			const id = $(e.currentTarget).data("sort");
			state.sort = state.sort && state.sort.id === id ? { id, dir: -state.sort.dir } : { id, dir: 1 };
			render();
		});
		$body.find(".md-toolbar .md-seg").on("click", "button", (e) => { state.view = $(e.currentTarget).data("view"); render(); });
		const $q = $body.find(".md-search input");
		if (state.focus_search) { $q.trigger("focus"); $q[0].setSelectionRange(state.search.length, state.search.length); }
		$q.on("input", frappe.utils.debounce((e) => {
			state.search = e.target.value.trim().toLowerCase();
			state.focus_search = true;
			render();
			state.focus_search = false;
		}, 200));
		$body.find(".md-send").on("click", "button", (e) => { prefs.send = cint($(e.currentTarget).data("send")); save_prefs(); render(); });
		$body.find(".md-open").on("change", (e) => { prefs.open = e.target.checked ? 1 : 0; save_prefs(); });
		const picked = () => all.filter((r) => state.checked.has(key(r)));
		$body.find(".md-push").on("click", () => push(picked()));
		$body.find(".md-status").on("click", () => refresh_statuses(picked().length ? picked() : all));
		$body.find(".md-show").on("click", () => {
			const r = picked().find((x) => x.transferred_at);
			if (!r) return frappe.msgprint(__("Позначте документ, уже переданий у M.E.Doc"));
			beeone_app.medoc.connector("/v1/show", { id: r.medoc_id }).then((a) => {
				if (!a.ok) a.error === "no_connector" ? beeone_app.medoc.no_connector([]) : frappe.msgprint(esc(a.message));
			});
		});
		$body.find(".md-xml").on("click", () => {
			const items = picked().filter((r) => beeone_app.medoc.DOCTYPES.includes(r.doctype)).map((r) => ({ doctype: r.doctype, name: r.name }));
			if (!items.length) return frappe.msgprint(__("Позначте податкові документи або звіти: первинні документи файлом XML ДПС не формуються"));
			beeone_app.medoc.export_package(items, 0).then(() => reload());
		});
	}

	function push(rows) {
		if (!rows.length) return;
		const send = cint(prefs.send);
		const go = () => beeone_app.medoc.transfer(rows.map((r) => ({ doctype: r.doctype, name: r.name,
			title: prefs.tab === "reports" ? `${r.title} (${date(r.period_from)} — ${date(r.period_to)})` : `${__(r.type || r.doctype)} № ${r.number || r.name} · ${r.party || ""}` })),
			{ send, open: !!prefs.open }).then((s) => s && reload());
		if (!send) return go();
		frappe.confirm(send === 1
			? __("Документи буде підготовлено до відправки в ДПС. Підписи КЕП накладаються в M.E.Doc. Продовжити?")
			: __("Документи буде підготовлено до відправки контрагенту. Підписи КЕП накладаються в M.E.Doc. Продовжити?"), go);
	}

	function refresh_statuses(rows) {
		const ids = rows.filter((r) => r.transferred_at && r.medoc_id).map((r) => r.medoc_id);
		if (!ids.length) return frappe.msgprint(__("Серед вибраних немає документів, переданих у M.E.Doc"));
		frappe.show_alert({ message: __("Запитую статуси в M.E.Doc…"), indicator: "blue" });
		return beeone_app.medoc.connector("/v1/status", { ids }, 120000).then((a) => {
			if (!a.ok) return a.error === "no_connector" ? beeone_app.medoc.no_connector([]) : frappe.msgprint(esc(a.message));
			return frappe.xcall(DOCKING + "save_statuses", { statuses: a.statuses || {} }).then(() => {
				frappe.show_alert({ message: __("Статуси оновлено: {0}", [ids.length]), indicator: "green" });
				reload();
			});
		});
	}

	// ---------------------------------------------------------------- «Налаштування»
	function render_settings() {
		const s = state.settings;
		const i = state.info || {};
		$body.html(`<div class="md-grid2">
			<div class="md-panel"><h4>${ICONS.plug}${__("HiveFirm Конектор")}</h4>
				<p>${__("Невелика програма на комп'ютері з M.E.Doc: сайт передає їй документи, а вона — у M.E.Doc через його COM, як «Медова стиковка» з 1С.")}</p>
				<ol class="md-steps">
					<li><b>${__("Завантажте")}</b> ${__("конектор для свого M.E.Doc:")}<div class="md-dl" style="margin-top: 6px;">
						<a class="md-btn" href="${esc((s.downloads || {}).x64)}" download>${ICONS.file}beeone-medoc.exe · 64-bit</a>
						<a class="md-btn" href="${esc((s.downloads || {}).x86)}" download>${ICONS.file}32-bit</a></div></li>
					<li><b>${__("Запустіть")}</b> ${__("один раз — він встановиться в профіль користувача Windows і запускатиметься разом з Windows. На синьому вікні Windows: «Докладніше» → «Виконати однаково».")}</li>
					<li><b>${__("Дозвольте")}</b> ${__("цьому сайту передавати документи (вікно конектора і запит браузера про локальну мережу).")}</li>
				</ol>
				<dl class="md-kv">
					<dt>${__("Конектор")}</dt><dd>${state.info ? esc(i.connector) : `<span class="md-pill bad">${__("не відповідає")}</span>`}</dd>
					<dt>${__("M.E.Doc")}</dt><dd>${state.info ? (i.running ? esc(i.medoc) : __("не запущено")) : "—"}</dd>
					<dt>${__("Підприємство в M.E.Doc")}</dt><dd>${state.info && i.edrpou ? __("ЄДРПОУ {0}", [esc(i.edrpou)]) : "—"}</dd>
					<dt>${__("Журнал")}</dt><dd class="md-muted">%LOCALAPPDATA%\\HiveFirm\\Medoc\\connector.log</dd>
				</dl>
				<div style="margin-top: 12px;"><button class="md-btn md-recheck2">${ICONS.refresh}${__("Перевірити підключення")}</button></div>
			</div>
			<div class="md-panel"><h4>${ICONS.send}${__("Після передачі")}</h4>
				<p>${__("Що робити з документом у M.E.Doc одразу після передачі (те саме перемикається внизу списку).")}</p>
				<div class="md-radio">${[[0, __("Лишити чернеткою"), __("Документ з'явиться в M.E.Doc; підписати і відправити — вручну.")],
					[1, __("Підготувати до відправки в ДПС"), __("M.E.Doc поставить документ у чергу на відправку; лишиться накласти КЕП.")],
					[2, __("Підготувати до відправки контрагенту"), __("Для первинних документів: обмін з контрагентом через M.E.Doc.")]]
					.map(([v, l, d]) => `<label class="${cint(prefs.send) === v ? "on" : ""}"><input type="radio" name="md-send" value="${v}" ${cint(prefs.send) === v ? "checked" : ""}><div><b>${l}</b><span>${d}</span></div></label>`).join("")}</div>
				<label class="md-switch"><input type="checkbox" class="md-open" ${prefs.open ? "checked" : ""}><i></i>${__("Відкривати документи в M.E.Doc після передачі")}</label>
				<p class="md-muted" style="margin-top: 14px; font-size: 12px;">${__("Повторна передача оновлює той самий документ у M.E.Doc (той самий ідентифікатор), дублів не буде. Підприємство, відкрите в M.E.Doc, має збігатися з організацією документа. Потрібна можливість «Інтеграція» M.E.Doc — та сама, що для «Медової стиковки».")}</p>
			</div>
			<div class="md-panel" style="grid-column: 1 / -1;"><h4>${ICONS.reports}${__("Форми звітів у M.E.Doc")}</h4>
				<p>${__("Конектор один раз вивчає кожен бланк звіту у вашому M.E.Doc і запам'ятовує, яке поле якому рядку XML ДПС відповідає. Після оновлення M.E.Doc форму можна вивчити заново.")}</p>
				<div class="md-forms-list"><div class="md-skel" style="width: 60%;"></div></div>
			</div>
		</div>`);
		$body.find(".md-recheck2").on("click", () => check_connector().then(render_settings));
		$body.find("input[name=md-send]").on("change", (e) => { prefs.send = cint(e.target.value); save_prefs(); render_settings(); });
		$body.find(".md-open").on("change", (e) => { prefs.open = e.target.checked ? 1 : 0; save_prefs(); });
		frappe.db.get_list("MEDoc Form Map", { fields: ["name", "medoc_version", "calibrated_at", "fields_count", "matched_count"], order_by: "name asc", limit: 200 })
			.then((forms) => {
				$body.find(".md-forms-list").html(forms.length ? `<table class="md-forms"><thead><tr><th>${__("Бланк")}</th><th>${__("Версія M.E.Doc")}</th>
					<th>${__("Вивчено")}</th><th class="r">${__("Полів")}</th><th class="r">${__("Зіставлено")}</th><th></th></tr></thead><tbody>${forms.map((f) => `<tr>
					<td><b>${esc(f.name)}</b></td><td>${esc(f.medoc_version)}</td><td>${esc(frappe.datetime.str_to_user(f.calibrated_at))}</td>
					<td class="r">${f.fields_count}</td><td class="r">${f.matched_count}</td>
					<td class="r"><a class="md-link md-relearn" data-blank="${esc(f.name)}" href="#">${__("Вивчити заново")}</a></td></tr>`).join("")}</tbody></table>`
					: `<div class="md-muted">${__("Ще жодної: форма вивчиться сама під час першої передачі звіту.")}</div>`);
				$body.find(".md-relearn").on("click", (e) => {
					e.preventDefault();
					const blank = $(e.currentTarget).data("blank");
					const today = frappe.datetime.get_today().slice(0, 8) + "01";
					frappe.dom.freeze(__("Вивчаю форму {0} у M.E.Doc…", [blank]));
					beeone_app.medoc.calibrate([{ blank, period: today, period_type: 0, kind: "report" }])
						.then(() => frappe.show_alert({ message: __("Форму {0} вивчено", [blank]), indicator: "green" }),
							(err) => frappe.msgprint(esc(err.message || err)))
						.finally(() => { frappe.dom.unfreeze(); render_settings(); });
				});
			});
	}

	frappe.xcall(DOCKING + "settings").then((s) => {
		state.settings = s || {};
		org.set_value(s.organization);
		check_connector();
		const q = prefs.quick && beeone_app.medoc_docking.period(prefs.quick) ? prefs.quick : null;
		quiet = true;
		const dates = q ? beeone_app.medoc_docking.period(q) : [s.date_from, s.date_to];
		if (q) $quick.find(`[data-q=${q}]`).addClass("on");
		Promise.all([from.set_value(dates[0]), to.set_value(dates[1])]).then(() => {
			quiet = false;
			show_tab(prefs.tab || "tax");
		});
	});
};

frappe.pages["medoc-docking"] = frappe.pages["medoc-docking"] || {};
frappe.pages["medoc-docking"].on_page_load = init_medoc_docking;
frappe.pages["medoc_docking"] = frappe.pages["medoc_docking"] || {};
frappe.pages["medoc_docking"].on_page_load = init_medoc_docking;
