// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Банківська виписка» (docs/гроші/банківська-виписка.md): the workplace of the bank statement. The account cards of the
// organization, the period, the balances and the turnovers; the lines of the statement by days with the documents
// entered without a statement; loading a file (drag and drop anywhere, the format, the account and the columns are
// found by the file) or the statement of the bank API; the manual allocation of a line in the side panel (kind,
// counterparty, contract, cash flow item, the breakdown by the open documents of the counterparty); creating, posting,
// linking and unlinking the documents. The server side is beeone_app.money.bank_statement.
frappe.provide("beeone_app.bank_statement");

const BS = "beeone_app.money.bank_statement.";
const BS_PREFS = "beeone_bank_statement";

const BS_ICONS = {
	logo: '<svg viewBox="0 0 52 52"><defs><linearGradient id="bsg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3b82f6"/><stop offset="1" stop-color="#0f9f6e"/></linearGradient></defs><rect x="3" y="3" width="46" height="46" rx="14" fill="url(#bsg)"/><path d="M14 22h24M16 22v12M22.7 22v12M29.3 22v12M36 22v12M13 36.5h26M26 13l12 6.5H14z" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>',
	upload: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/></svg>',
	cloud: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 16.6A4.5 4.5 0 0 0 17.5 8h-1.3A7 7 0 1 0 4 14.9"/><path d="M12 12v9M8 17l4 4 4-4"/></svg>',
	settings: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></svg>',
	plus: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
	in: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"><path d="M17 7 7 17M16 17H7V8"/></svg>',
	out: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 17 17 7M8 7h9v9"/></svg>',
	check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
	alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/></svg>',
	info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>',
	search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>',
	refresh: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/></svg>',
	doc: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/></svg>',
	link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/></svg>',
	open: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>',
	wand: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="m15 4 5 5L9 20H4v-5z"/><path d="M12.5 6.5l5 5"/></svg>',
	x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M18 6 6 18M6 6l12 12"/></svg>',
	skip: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M4.9 4.9l14.2 14.2"/></svg>',
	trash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/></svg>',
	empty: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 21h16M5 21V10M19 21V10M9.5 21V10M14.5 21V10M3 10l9-6 9 6z"/></svg>',
	hand: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 11V5a1.5 1.5 0 0 1 3 0v5M12 10V3.5a1.5 1.5 0 0 1 3 0V10M15 10V5.5a1.5 1.5 0 0 1 3 0V14a7 7 0 0 1-7 7h-.6a7 7 0 0 1-5.3-2.4L2.6 15.4a1.6 1.6 0 0 1 2.3-2.2L7 15V8a1.5 1.5 0 0 1 3 0"/></svg>',
	unpost: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/></svg>',
};

const BS_STATES = {
	new: __("Не розпізнано"),
	matched: __("Готово до проведення"),
	error: __("Помилка"),
	draft: __("Чернетка"),
	posted: __("Проведено"),
	skipped: __("Пропущено"),
};
// the colour of the badge of a bank by the MFO inside the IBAN (UAkk MMMMMM …)
const BS_BANKS = {
	"305299": ["П", "#16a34a"], "322001": ["У", "#475569"], "334851": ["ПУ", "#e11d48"], "300465": ["О", "#15803d"],
	"380805": ["Р", "#ca8a04"], "300528": ["ОТ", "#65a30d"], "322669": ["УГ", "#0e7490"], "899998": ["К", "#7c3aed"],
	"320649": ["М", "#111827"], "300335": ["Р", "#ca8a04"], "351005": ["УК", "#2563eb"], "300614": ["К", "#0369a1"],
};

beeone_app.bank_statement.period = function (kind) {
	const today = frappe.datetime.str_to_obj(frappe.datetime.get_today());
	const ymd = (d) => frappe.datetime.obj_to_str(d);
	const y = today.getFullYear(), m = today.getMonth();
	switch (kind) {
		case "today": return [ymd(today), ymd(today)];
		case "yesterday": { const d = new Date(today); d.setDate(d.getDate() - 1); return [ymd(d), ymd(d)]; }
		case "week": {
			const monday = new Date(today);
			monday.setDate(today.getDate() - ((today.getDay() + 6) % 7));
			return [ymd(monday), ymd(today)];
		}
		case "month": return [ymd(new Date(y, m, 1)), ymd(today)];
		case "last_month": return [ymd(new Date(y, m - 1, 1)), ymd(new Date(y, m, 0))];
		case "quarter": return [ymd(new Date(y, Math.floor(m / 3) * 3, 1)), ymd(today)];
	}
	return null;
};

frappe.pages["bank_statement"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Банківська виписка"), single_column: true });
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const money = (v) => format_number(Math.abs(v || 0), null, 2);
	const signed = (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + money(v);
	const date = (v) => (v ? frappe.datetime.str_to_user(String(v).slice(0, 10)) : "");
	const round2 = (v) => Math.round((parseFloat(v) || 0) * 100) / 100;
	const prefs = Object.assign({ quick: "month", view: "todo", org: "", account: "", create_docs: 1, auto_post: 0, create_parties: 0 },
		JSON.parse(localStorage.getItem(BS_PREFS) || "{}"));
	const save_prefs = () => localStorage.setItem(BS_PREFS, JSON.stringify(prefs));
	const state = { ctx: null, rows: [], figures: null, checked: new Set(), cur: null, search: "", loading: false, docs: null };

	$(page.body).html(`<div class="bs">
		<div class="bs-hero">
			<div class="bs-brand"><div class="bs-logo">${BS_ICONS.logo}</div>
				<div><h2>${__("Банківська виписка")}</h2><p>${__("Завантажте виписку — HiveFirm розпізнає контрагентів, договори й документи, а решту рознесете в два кліки")}</p></div></div>
			<div class="bs-hero-acts">
				<button class="bs-btn ghost bs-settings" title="${__("Обмін з банком через API")}">${BS_ICONS.settings}<span>${__("Банк-API")}</span></button>
				<button class="bs-btn bs-fetch" style="display:none">${BS_ICONS.cloud}<span>${__("Отримати з банку")}</span></button>
				<button class="bs-btn primary big bs-upload">${BS_ICONS.upload}<span>${__("Завантажити виписку")}</span></button>
			</div>
		</div>
		<div class="bs-bar"><div class="bs-org"><label>${__("Організація")}</label></div><div class="bs-accounts"></div></div>
		<div class="bs-filters"></div>
		<div class="bs-kpis"></div>
		<div class="bs-work">
			<div class="bs-card bs-main">
				<div class="bs-toolbar">
					<div class="bs-seg"></div><span class="sp"></span>
					<button class="bs-btn icon bs-recognize-all" title="${__("Ще раз розпізнати нерозпізнані рядки")}">${BS_ICONS.wand}</button>
					<button class="bs-btn bs-add" title="${__("Рядок вручну")}">${BS_ICONS.plus}<span>${__("Рядок вручну")}</span></button>
					<button class="bs-btn icon ghost bs-reload" title="${__("Оновити")}">${BS_ICONS.refresh}</button>
				</div>
				<div class="bs-bulk"></div>
				<div class="bs-scroll"></div>
			</div>
			<div class="bs-side"></div>
		</div>
		<input type="file" class="bs-file-input" accept=".txt,.csv,.xlsx,.xml,.xls" style="display:none">
	</div>
	<div class="bs-overlay"><div>${BS_ICONS.upload}${__("Відпустіть файл виписки")}<div class="bs-muted" style="font-size:12.5px;font-weight:500;margin-top:4px">${__("1С / iBank2 (TXT), CSV, XLSX, XML")}</div></div></div>`);
	const $bs = $(page.body).find(".bs");
	const $scroll = $bs.find(".bs-scroll");
	const $side = $bs.find(".bs-side");
	const $overlay = $(page.body).find(".bs-overlay");

	// ---------------------------------------------------------------- the filters
	const control = (parent, df) => {
		const c = frappe.ui.form.make_control({ df: { ...df, label: "" }, parent, render_input: true });
		c.refresh();
		return c;
	};
	const org = control($bs.find(".bs-org"), { fieldname: "organization", fieldtype: "Link", options: "Organization",
		get_query: () => ({ filters: { deletion_mark: 0 } }),
		change: () => { if (org.get_value() !== prefs.org) { prefs.org = org.get_value(); prefs.account = ""; save_prefs(); render_accounts(); reload(); } } });
	const $filters = $bs.find(".bs-filters");
	const $quick = $(`<div class="bs-f"><label>${__("Період")}</label><div class="bs-chips">${[
		["today", __("Сьогодні")], ["yesterday", __("Вчора")], ["week", __("Тиждень")], ["month", __("Місяць")],
		["last_month", __("Мин. місяць")], ["quarter", __("Квартал")]].map(([k, l]) => `<button class="bs-chip" data-q="${k}">${l}</button>`).join("")}</div></div>`)
		.appendTo($filters);
	const $range = $('<div class="bs-range"></div>').appendTo($filters);
	let quiet = false;
	const from = control($(`<div class="bs-f"><label>${__("З")}</label></div>`).appendTo($range), { fieldname: "date_from", fieldtype: "Date", change: () => custom_dates() });
	const to = control($(`<div class="bs-f"><label>${__("По")}</label></div>`).appendTo($range), { fieldname: "date_to", fieldtype: "Date", change: () => custom_dates() });
	$(`<div class="bs-search">${BS_ICONS.search}<input type="search" placeholder="${__("Пошук: контрагент, призначення, сума…")}"></div>`).appendTo($filters)
		.find("input").on("input", frappe.utils.debounce((e) => { state.search = e.target.value.trim().toLowerCase(); render_table(); }, 200));

	function set_quick(q, silent) {
		const range = beeone_app.bank_statement.period(q);
		if (!range) return Promise.resolve();
		prefs.quick = q; save_prefs();
		$quick.find(".bs-chip").removeClass("on").filter(`[data-q=${q}]`).addClass("on");
		quiet = true;
		return Promise.all([from.set_value(range[0]), to.set_value(range[1])]).then(() => { quiet = false; if (!silent) reload(); });
	}
	function custom_dates() {
		if (quiet) return;
		$quick.find(".bs-chip").removeClass("on");
		prefs.quick = ""; save_prefs();
		reload();
	}
	$quick.on("click", ".bs-chip", (e) => set_quick($(e.currentTarget).data("q")));

	// ---------------------------------------------------------------- the accounts
	const account = () => (state.ctx ? state.ctx.accounts.find((a) => a.name === prefs.account) : null);
	function render_accounts() {
		const list = (state.ctx ? state.ctx.accounts : []).filter((a) => a.owner === org.get_value());
		if (!list.some((a) => a.name === prefs.account)) {
			prefs.account = (list.find((a) => !a.is_closed) || list[0] || {}).name || "";
			save_prefs();
		}
		const $acc = $bs.find(".bs-accounts").empty();
		if (!list.length) {
			$acc.html(`<div class="bs-acc" style="cursor:default">${__("В організації немає банківських рахунків")}</div>`);
		}
		for (const a of list) {
			const iban = String(a.iban || "");
			const [letter, color] = BS_BANKS[iban.slice(4, 10)] || [(a.bank_title || a.title || "Б").replace(/^(АТ|ПАТ|АБ|КБ|ПуАТ|"|«|\s)+/g, "").slice(0, 1).toUpperCase(), "#64748b"];
			$(`<button class="bs-acc ${a.name === prefs.account ? "on" : ""} ${a.is_closed ? "closed" : ""}" data-name="${esc(a.name)}" title="${esc(a.title)}">
				<span class="bs-acc-badge" style="--c:${color}">${esc(letter)}</span>
				<span class="bs-acc-text"><div class="bs-acc-title">${esc(a.bank_title || a.title)}</div>
				<div class="bs-acc-sub">${esc(iban ? iban.slice(0, 4) + " … " + iban.slice(-6) : a.name)} · ${esc(a.currency)}</div></span>
				${a.api ? `<span class="bs-acc-tag">API</span>` : ""}</button>`).appendTo($acc);
		}
		const a = account();
		$bs.find(".bs-fetch").toggle(!!(a && a.api));
	}
	$bs.find(".bs-accounts").on("click", ".bs-acc[data-name]", (e) => {
		prefs.account = $(e.currentTarget).data("name"); save_prefs();
		state.cur = null;
		render_accounts(); reload();
	});

	// ---------------------------------------------------------------- the data
	function reload(keep) {
		if (!prefs.account || !from.get_value() || !to.get_value()) { state.rows = []; state.figures = null; render(); return Promise.resolve(); }
		state.loading = !keep;
		if (!keep) render_table();
		return frappe.xcall(BS + "statement", { bank_account: prefs.account, date_from: from.get_value(), date_to: to.get_value() }).then((r) => {
			state.rows = r.rows || [];
			state.figures = r.figures;
			state.loading = false;
			const keys = new Set(state.rows.map((x) => x.key));
			state.checked = new Set([...state.checked].filter((k) => keys.has(k)));
			if (state.cur && !keys.has(state.cur)) state.cur = null;
			render();
		}, () => { state.loading = false; render(); });
	}
	const cur_row = () => state.rows.find((r) => r.key === state.cur);
	const todo = (r) => ["new", "matched", "error"].includes(r.state);

	// ---------------------------------------------------------------- the figures
	function render_kpis() {
		const f = state.figures;
		const $k = $bs.find(".bs-kpis");
		if (!f) return $k.empty();
		const cur = f.currency || "";
		const lines = f.lines || 0;
		const counts = f.counts || {};
		const pct = (n) => (lines ? (100 * n) / lines : 0);
		const diff = (a, b) => (round2(a) !== round2(b) ? `<span class="diff">${__("в обліку")} ${money(b)}</span>` : `${__("в обліку")} ${money(b)}`);
		$k.html(`
			<div class="bs-kpi opt"><div class="l">${__("Залишок на початок")}</div><div class="v">${f.opening == null ? "—" : money(f.opening)}<small>${esc(cur)}</small></div>
				<div class="s">${__("за обліком на")} ${date(from.get_value())}</div></div>
			<div class="bs-kpi in"><div class="l">${BS_ICONS.in}${__("Надійшло")}</div><div class="v">${money(f.statement_in)}</div>
				<div class="s">${lines ? diff(f.statement_in, f.books_in) : `${__("в обліку")} ${money(f.books_in)}`}</div></div>
			<div class="bs-kpi out"><div class="l">${BS_ICONS.out}${__("Списано")}</div><div class="v">${money(f.statement_out)}</div>
				<div class="s">${lines ? diff(f.statement_out, f.books_out) : `${__("в обліку")} ${money(f.books_out)}`}</div></div>
			<div class="bs-kpi"><div class="l">${__("Залишок на кінець")}</div><div class="v">${f.closing == null ? "—" : money(f.closing)}<small>${esc(cur)}</small></div>
				<div class="s">${__("за обліком на")} ${date(to.get_value())}</div></div>
			<div class="bs-kpi"><div class="l">${__("Рознесено")}</div><div class="v">${lines ? `${f.done}<small>/ ${lines}</small>` : "—"}</div>
				<div class="bs-progress"><i class="p" style="width:${pct(counts.posted || 0)}%"></i><i class="d" style="width:${pct(counts.draft || 0)}%"></i><i class="s" style="width:${pct(counts.skipped || 0)}%"></i></div></div>`);
	}

	// ---------------------------------------------------------------- the table
	const VIEWS = [
		["todo", __("До рознесення"), todo],
		["error", __("Помилки"), (r) => r.state === "error"],
		["draft", __("Чернетки"), (r) => r.state === "draft"],
		["posted", __("Проведені"), (r) => r.state === "posted"],
		["skipped", __("Пропущені"), (r) => r.state === "skipped"],
		["all", __("Усі"), () => true],
	];
	function render_seg() {
		$bs.find(".bs-seg").html(VIEWS.map(([v, l, f]) => {
			const n = state.rows.filter(f).length;
			return `<button data-v="${v}" class="${prefs.view === v ? "on" : ""}">${l}<i>${n || ""}</i></button>`;
		}).join(""));
	}
	$bs.find(".bs-seg").on("click", "button", (e) => { prefs.view = $(e.currentTarget).data("v"); save_prefs(); render_seg(); render_table(); });

	function visible_rows() {
		const view = (VIEWS.find((v) => v[0] === prefs.view) || VIEWS[0])[2];
		const q = state.search;
		return state.rows.filter(view).filter((r) => !q || [r.party_name, r.counterparty_title, r.purpose, r.number, r.party_code, r.kind_label,
			r.document, money(r.amount), String(Math.abs(r.amount))].some((v) => String(v || "").toLowerCase().includes(q)));
	}
	function pill(r) {
		return `<span class="bs-pill ${r.state}">${BS_STATES[r.state] || r.state}</span>`;
	}
	function render_table() {
		if (state.loading) {
			$scroll.html(`<table class="bs-t"><tbody>${Array.from({ length: 8 }, () => `<tr><td colspan="6"><div class="bs-skel" style="width:${40 + Math.random() * 55}%"></div></td></tr>`).join("")}</tbody></table>`);
			return;
		}
		if (!prefs.account) {
			$scroll.html(`<div class="bs-empty">${BS_ICONS.empty}<b>${__("Виберіть організацію і рахунок")}</b></div>`);
			return;
		}
		const rows = visible_rows();
		if (!state.rows.length) {
			$scroll.html(`<div style="padding:22px"><div class="bs-drop">${BS_ICONS.upload}<b>${__("Перетягніть сюди файл виписки")}</b>
				<span>${__("або натисніть, щоб вибрати файл. 1С / iBank2 (TXT), CSV, XLSX, XML — формат, рахунок і колонки визначаться самі")}</span></div></div>`);
			return;
		}
		if (!rows.length) {
			$scroll.html(`<div class="bs-empty">${BS_ICONS.check}<b>${prefs.view === "todo" ? __("Усе рознесено") : __("Нічого не знайдено")}</b>
				${prefs.view === "todo" ? __("Немає рядків, що чекають на рознесення за цей період") : ""}</div>`);
			return;
		}
		const all = rows.every((r) => state.checked.has(r.key));
		let html = `<table class="bs-t"><thead><tr><th class="ck"><input type="checkbox" class="bs-all" ${all ? "checked" : ""}></th>
			<th style="text-align:right">${__("Сума")}</th><th>${__("Контрагент")}</th><th class="what">${__("Призначення платежу")}</th><th style="text-align:right">${__("Стан")}</th></tr></thead><tbody>`;
		let day = null;
		for (const r of rows) {
			if (r.date !== day) {
				day = r.date;
				const of_day = rows.filter((x) => x.date === day);
				const inc = of_day.filter((x) => x.amount > 0).reduce((s, x) => s + x.amount, 0);
				const out = of_day.filter((x) => x.amount < 0).reduce((s, x) => s - x.amount, 0);
				const d = frappe.datetime.str_to_obj(day);
				const wd = d.toLocaleDateString("uk-UA", { weekday: "long" });
				html += `<tr class="day"><td colspan="5">${date(day)} · ${esc(wd)}<span class="tot">${inc ? `<span class="bs-in">+${money(inc)}</span>` : ""}${out ? `<span class="bs-out">−${money(out)}</span>` : ""}</span></td></tr>`;
			}
			const dir = r.amount > 0 ? "in" : "out";
			const recognized = r.counterparty_title && r.counterparty_title !== r.party_name;
			const who = r.source === "document" ? r.counterparty_title || r.kind_label || "—" : r.party_name || r.counterparty_title || "—";
			const sub = r.source === "document"
				? `<div class="sub">${__("Без виписки")}</div>`
				: r.counterparty
					? `<div class="sub ok">${BS_ICONS.check} ${esc(recognized ? r.counterparty_title : r.party_code || __("контрагент знайдений"))}${r.contract_title ? " · " + esc(r.contract_title) : ""}</div>`
					: `<div class="sub">${esc([r.party_code, r.party_iban].filter(Boolean).join(" · ") || "")}</div>`;
			const doc = r.document ? `<a class="bs-link doc" href="/app/${frappe.router.slug(r.document_type)}/${encodeURIComponent(r.document)}" data-open="1">${esc(r.document)}</a>` : "";
			html += `<tr class="bs-r ${state.cur === r.key ? "cur" : ""}" data-key="${esc(r.key)}">
				<td class="ck"><input type="checkbox" ${state.checked.has(r.key) ? "checked" : ""}></td>
				<td class="amt bs-${dir}"><span class="bs-dir ${dir}">${BS_ICONS[dir]}</span>${signed(r.amount)}</td>
				<td class="who"><b title="${esc(who)}">${esc(who)}</b>${sub}</td>
				<td class="what"><div class="p" title="${esc(r.purpose)}">${esc(r.purpose) || '<span class="bs-muted">—</span>'}</div>
					${r.kind_label ? `<span class="bs-kind">${esc(r.kind_label)}</span>` : ""}${r.number ? `<span class="bs-tag">№ ${esc(r.number)}</span>` : ""}${r.manual ? `<span class="bs-tag">${__("вручну")}</span>` : ""}</td>
				<td class="st">${pill(r)}${doc}</td></tr>`;
		}
		$scroll.html(html + "</tbody></table>");
	}
	$scroll.on("click", ".bs-drop", () => pick_file());
	$scroll.on("click", "a[data-open]", (e) => { e.stopPropagation(); });
	$scroll.on("change", ".bs-all", (e) => {
		for (const r of visible_rows()) e.target.checked ? state.checked.add(r.key) : state.checked.delete(r.key);
		render_table(); render_bulk();
	});
	$scroll.on("click", "td.ck", (e) => e.stopPropagation());
	$scroll.on("change", "tr.bs-r td.ck input", (e) => {
		const key = $(e.target).closest("tr").data("key");
		e.target.checked ? state.checked.add(key) : state.checked.delete(key);
		render_bulk();
	});
	$scroll.on("click", "tr.bs-r", (e) => select($(e.currentTarget).data("key")));

	function select(key, scroll) {
		state.cur = key;
		$scroll.find("tr.bs-r").removeClass("cur").filter((_, el) => $(el).data("key") === key).addClass("cur");
		if (scroll) {
			const el = $scroll.find("tr.bs-r.cur")[0];
			if (el) el.scrollIntoView({ block: "nearest" });
		}
		render_side();
	}
	function move(step) {
		const rows = visible_rows();
		if (!rows.length) return;
		const i = rows.findIndex((r) => r.key === state.cur);
		const next = rows[Math.min(rows.length - 1, Math.max(0, i < 0 ? 0 : i + step))];
		select(next.key, true);
	}

	// ---------------------------------------------------------------- the bulk commands
	const BULK = [
		["create", __("Створити документи"), BS_ICONS.doc, (r) => ["new", "matched", "error"].includes(r.state) && r.source === "line"],
		["create_post", __("Створити і провести"), BS_ICONS.check, (r) => ["new", "matched", "error"].includes(r.state) && r.source === "line", "can_post"],
		["post", __("Провести"), BS_ICONS.check, (r) => r.state === "draft", "can_post"],
		["unpost", __("Скасувати проведення"), BS_ICONS.unpost, (r) => r.state === "posted", "can_post"],
		["recognize", __("Розпізнати"), BS_ICONS.wand, (r) => r.line_state === "new"],
		["skip", __("Пропустити"), BS_ICONS.skip, (r) => ["new", "matched", "error"].includes(r.state) && r.source === "line"],
		["return", __("Повернути"), BS_ICONS.unpost, (r) => r.state === "skipped"],
		["unlink", __("Відв'язати документ"), BS_ICONS.link, (r) => r.source === "line" && r.document && (r.state === "draft" || r.linked)],
		["delete", __("Видалити рядки"), BS_ICONS.trash, (r) => r.source === "line" && !r.document],
	];
	function render_bulk() {
		const $b = $bs.find(".bs-bulk");
		const rows = state.rows.filter((r) => state.checked.has(r.key));
		if (!rows.length) return $b.removeClass("on").empty();
		const sum = rows.reduce((s, r) => s + r.amount, 0);
		$b.addClass("on").html(`<span class="cnt">${__("Вибрано {0}", [rows.length])} · ${signed(sum)}</span>` +
			BULK.map(([id, label, icon, fits, right]) => {
				const n = rows.filter(fits).length;
				if (!n || (right && !state.ctx[right])) return "";
				return `<button class="bs-btn ${id === "delete" ? "danger" : ""}" data-cmd="${id}">${icon}<span>${label}${n !== rows.length ? ` (${n})` : ""}</span></button>`;
			}).join("") + `<span class="sp" style="flex:1"></span><button class="bs-btn ghost" data-cmd="clear">${BS_ICONS.x}<span>${__("Зняти вибір")}</span></button>`);
	}
	$bs.find(".bs-bulk").on("click", "[data-cmd]", (e) => {
		const cmd = $(e.currentTarget).data("cmd");
		if (cmd === "clear") { state.checked.clear(); render_table(); render_bulk(); return; }
		const spec = BULK.find((b) => b[0] === cmd);
		const rows = state.rows.filter((r) => state.checked.has(r.key)).filter(spec[3]);
		run(cmd, rows);
	});

	function names_of(rows) {
		return rows.map((r) => (r.source === "document" ? `D:${r.document_type}:${r.document}` : r.name));
	}
	function run(cmd, rows) {
		const names = names_of(rows);
		const go = (method, args, title) => frappe.xcall(BS + method, { names, ...(args || {}) }).then((r) => report(title, r));
		const opts = { create_counterparties: prefs.create_parties ? 1 : 0 };
		switch (cmd) {
			case "create": return go("create_documents", opts, __("Створення документів"));
			case "create_post": return go("create_documents", { ...opts, auto_post: 1 }, __("Створення і проведення"));
			case "post": return go("post_documents", null, __("Проведення"));
			case "unpost": return frappe.confirm(__("Скасувати проведення {0} документів? Вони стануть чернетками.", [names.length]), () => go("unpost_documents", null, __("Скасування проведення")));
			case "recognize": return go("recognize", null, __("Розпізнавання"));
			case "skip": return go("skip", null, __("Пропуск рядків"));
			case "return": return go("return_lines", null, __("Повернення рядків"));
			case "unlink": return frappe.confirm(__("Відв'язати документи від {0} рядків? Чернетки, створені з виписки, буде видалено.", [names.length]), () => go("unlink_documents", null, __("Відв'язування")));
			case "delete": return frappe.confirm(__("Видалити {0} рядків виписки без документів?", [names.length]), () => go("delete_lines", null, __("Видалення рядків")));
		}
	}
	function report(title, r) {
		r = r || {};
		const errors = r.error_rows || [];
		if (errors.length) {
			frappe.msgprint({
				title, indicator: "orange",
				message: `${__("Виконано")}: ${r.processed || 0}; ${__("помилок")}: ${errors.length}<br><br>` +
					errors.slice(0, 30).map((e) => `<div style="margin-bottom:4px">${e.line ? `<b>${esc(e.line)}</b>: ` : ""}${esc(e.message)}</div>`).join(""),
			});
		} else {
			let msg = `${title}: ${__("готово")}`;
			if (r.processed !== undefined) msg = `${title}: ${r.processed}`;
			if (r.linked) msg += ` · ${__("прив'язано до наявних документів")}: ${r.linked}`;
			frappe.show_alert({ message: msg, indicator: "green" });
		}
		state.checked.clear();
		return reload(true);
	}

	// ---------------------------------------------------------------- the side panel
	function kinds_of(r) {
		return state.ctx.kinds[r.amount > 0 ? "in" : "out"];
	}
	function render_side() {
		const r = cur_row();
		$bs.find(".bs-work").toggleClass("noside", false);
		state.docs = null;
		if (!r) {
			$side.html(`<div class="bs-side-empty">${BS_ICONS.hand}<div><b>${__("Виберіть рядок виписки")}</b></div>
				<div>${__("Тут можна вказати вид операції, контрагента, договір і розподілити оплату за документами")}</div>
				<div class="bs-keys"><kbd>↑</kbd> <kbd>↓</kbd> ${__("рядки")} · <kbd>Ctrl</kbd>+<kbd>Enter</kbd> ${__("створити й провести")} · <kbd>Esc</kbd> ${__("закрити")}</div></div>`);
			return;
		}
		const dir = r.amount > 0 ? "in" : "out";
		const head = `<div class="bs-side-head">
			<div class="bs-side-top">${pill(r)}<span class="sp"></span>
				<button class="bs-btn icon ghost" data-nav="-1" title="${__("Попередній")} (↑)">‹</button>
				<button class="bs-btn icon ghost" data-nav="1" title="${__("Наступний")} (↓)">›</button>
				<button class="bs-btn icon ghost" data-close="1" title="${__("Закрити")} (Esc)">${BS_ICONS.x}</button></div>
			<div class="bs-side-amt bs-${dir}">${signed(r.amount)}<small>${esc((account() || {}).currency || "")}</small></div>
			<div class="bs-side-meta">${date(r.date)}${r.number ? ` · № ${esc(r.number)}` : ""} · ${dir === "in" ? __("Надходження на рахунок") : __("Витрата з рахунку")}</div></div>`;
		const bank = r.source === "line" ? `<div class="bs-bank"><div class="n">${esc(r.party_name || "—")}</div>
			${r.party_code || r.party_iban ? `<div class="r">${esc([r.party_code && `${__("Код")} ${r.party_code}`, r.party_iban].filter(Boolean).join(" · "))}</div>` : ""}
			<div class="p">${esc(r.purpose) || '<span class="bs-muted">' + __("Без призначення") + "</span>"}</div></div>` : "";
		if (r.document || r.source === "document") return render_side_document(r, head, bank);
		render_side_allocation(r, head, bank);
	}

	function render_side_document(r, head, bank) {
		const posted = r.docstatus === 1;
		const can = state.ctx.can_post;
		$side.html(`${head}<div class="bs-side-body">${bank}
			<div class="bs-docbox"><div class="bs-ic ${posted ? "" : "draft"}">${posted ? BS_ICONS.check : BS_ICONS.doc}</div>
				<div style="min-width:0"><div class="t">${esc(__(r.document_type))} <a class="bs-link" href="/app/${frappe.router.slug(r.document_type)}/${encodeURIComponent(r.document)}">${esc(r.document)}</a></div>
				<div class="m">${posted ? __("Проведено") : __("Чернетка — перевірте й проведіть")}${r.kind_label ? " · " + esc(r.kind_label) : ""}</div>
				${r.counterparty_title ? `<div class="m">${esc(r.counterparty_title)}${r.contract_title ? " · " + esc(r.contract_title) : ""}</div>` : ""}</div></div>
			${r.linked ? `<div class="bs-hint">${BS_ICONS.link} ${__("Рядок прив'язано до документа, який уже був в обліку")}</div>` : ""}
			${r.source === "document" ? `<div class="bs-hint">${__("Документ внесено без виписки банку. Коли завантажите виписку, рядок з тією самою датою й сумою прив'яжеться до нього сам.")}</div>` : ""}
			</div>
			<div class="bs-side-foot">
				<button class="bs-btn" data-act="open">${BS_ICONS.open}<span>${__("Відкрити")}</span></button>
				${!posted && can ? `<button class="bs-btn ok" data-act="post">${BS_ICONS.check}<span>${__("Провести")}</span></button>` : ""}
				${posted && can ? `<button class="bs-btn" data-act="unpost">${BS_ICONS.unpost}<span>${__("Скасувати проведення")}</span></button>` : ""}
				<span class="sp"></span>
				${r.source === "line" && (!posted || r.linked) ? `<button class="bs-btn ghost danger" data-act="unlink" title="${r.linked ? __("Зняти зв'язок з документом") : __("Видалити чернетку й повернути рядок")}">${BS_ICONS.link}<span>${__("Відв'язати")}</span></button>` : ""}
			</div>`);
	}

	function render_side_allocation(r, head, bank) {
		const a = r.allocation || {};
		const kinds = kinds_of(r);
		const model = state.model = {
			kind: a.operation_kind || r.kind || "",
			rows: (a.rows || []).map((x) => ({ ...x })),
		};
		$side.html(`${head}<div class="bs-side-body">
			${r.error ? `<div class="bs-error">${BS_ICONS.alert}<div>${esc(r.error)}</div></div>` : ""}
			${bank}
			<div class="bs-sec"><div class="bs-lbl">${__("Вид операції")}</div><div class="bs-kinds">${kinds.map((k) =>
				`<button data-kind="${k.value}" class="${model.kind === k.value ? "on" : ""} ${r.kind === k.value ? "sugg" : ""}">${esc(k.label)}</button>`).join("")}</div></div>
			<div class="bs-sec bs-fields"></div>
			<div class="bs-sec bs-breakdown"></div>
			</div>
			<div class="bs-side-foot">
				<button class="bs-btn" data-act="save" title="${__("Запам'ятати рознесення, документ створити пізніше")}">${__("Зберегти")}</button>
				<button class="bs-btn" data-act="create">${BS_ICONS.doc}<span>${__("Створити")}</span></button>
				${state.ctx.can_post ? `<button class="bs-btn ok" data-act="create_post" title="Ctrl+Enter">${BS_ICONS.check}<span>${__("Створити і провести")}</span></button>` : ""}
				<span class="sp"></span>
				<button class="bs-btn icon ghost" data-act="link" title="${__("Прив'язати до документа, який уже є в обліку")}">${BS_ICONS.link}</button>
				${r.state === "skipped"
					? `<button class="bs-btn icon ghost" data-act="return" title="${__("Повернути в роботу")}">${BS_ICONS.unpost}</button>`
					: `<button class="bs-btn icon ghost" data-act="skip" title="${__("Пропустити: рядок не потребує документа")}">${BS_ICONS.skip}</button>`}
			</div>`);
		const $fields = $side.find(".bs-fields");
		const ctl = (label, df, hint) => {
			const $w = $(`<div class="bs-ctl"><label class="bs-lbl">${label}</label></div>`).appendTo($fields);
			const c = frappe.ui.form.make_control({ df: { ...df, label: "" }, parent: $w, render_input: true });
			c.refresh();
			if (hint) $(`<div class="bs-hint">${hint}</div>`).appendTo($w);
			return c;
		};
		const organization = (account() || {}).owner;
		const party = ctl(__("Контрагент"), { fieldname: "counterparty", fieldtype: "Link", options: "Counterparty",
			get_query: () => ({ filters: { is_group: 0, deletion_mark: 0 } }), change: () => {
				if (party.get_value() === model.counterparty) return;
				model.counterparty = party.get_value();
				contract.set_value("");
				model.rows = [];
				load_docs();
			} });
		const contract = ctl(__("Договір"), { fieldname: "contract", fieldtype: "Link", options: "Counterparty Contract",
			get_query: () => ({ filters: { counterparty: party.get_value() || "", organization, deletion_mark: 0 } }),
			change: () => { model.contract = contract.get_value(); render_breakdown(); } });
		const item = ctl(__("Стаття руху коштів"), { fieldname: "cash_flow_item", fieldtype: "Link", options: "Cash Flow Item",
			get_query: () => ({ filters: { is_group: 0, deletion_mark: 0 } }), change: () => { model.cash_flow_item = item.get_value(); } });
		const extra = {
			income_expense_item: ctl(r.amount > 0 ? __("Стаття доходів") : __("Стаття витрат"), { fieldname: "income_expense_item", fieldtype: "Link", options: "Income Expense Item",
				get_query: () => ({ filters: { is_group: 0, deletion_mark: 0, item_kind: r.amount > 0 ? "income" : "expense" } }),
				change: () => { model.income_expense_item = extra.income_expense_item.get_value(); } }),
			business_line: ctl(__("Напрям діяльності"), { fieldname: "business_line", fieldtype: "Link", options: "Business Line",
				change: () => { model.business_line = extra.business_line.get_value(); } }, __("Порожній — основний напрям з налаштувань обліку")),
			cash_box: ctl(__("Каса"), { fieldname: "cash_box", fieldtype: "Link", options: "Cash Box",
				get_query: () => ({ filters: { organization } }), change: () => { model.cash_box = extra.cash_box.get_value(); } }),
			loan: ctl(__("Кредит / позика"), { fieldname: "loan", fieldtype: "Link", options: "Loan",
				get_query: () => ({ filters: { organization, deletion_mark: 0 } }), change: () => { model.loan = extra.loan.get_value(); } }),
		};
		const comment = ctl(__("Коментар"), { fieldname: "comment", fieldtype: "Data", change: () => { model.comment = comment.get_value(); } });
		if (!r.counterparty && r.party_code && state.ctx.can_create_counterparties) {
			$(`<div class="bs-hint"><a class="bs-link bs-new-party">${BS_ICONS.plus} ${__("Створити контрагента «{0}» ({1})", [esc(r.party_name || r.party_code), esc(r.party_code)])}</a></div>`)
				.appendTo($(party.wrapper).closest(".bs-ctl"));
		}
		const ITEM_KINDS = { income_expense_item: ["other"], business_line: ["other"], cash_box: ["collection", "cash_withdrawal"], loan: ["loan_received", "loan_repayment"] };
		// the document keeps the counterparty only for these kinds (KIND_FIELDS of the bank documents)
		const NO_PARTY = ["collection", "cash_withdrawal", "currency_sale", "currency_exchange", "payroll", "from_acquirer", "other", "tax_payment"];
		const apply_kind = () => {
			for (const [f, ks] of Object.entries(ITEM_KINDS)) $(extra[f].wrapper).closest(".bs-ctl").toggle(ks.includes(model.kind));
			$(party.wrapper).closest(".bs-ctl").toggle(!NO_PARTY.includes(model.kind));
			$(contract.wrapper).closest(".bs-ctl").toggle(!NO_PARTY.includes(model.kind));
			$side.find(".bs-kinds button").removeClass("on").filter(`[data-kind="${model.kind}"]`).addClass("on");
		};
		quiet_set(party, r.counterparty || a.counterparty || "");
		quiet_set(contract, r.contract || "");
		quiet_set(item, a.cash_flow_item || "");
		for (const f of Object.keys(extra)) quiet_set(extra[f], a[f] || "");
		quiet_set(comment, a.comment || "");
		Object.assign(model, { counterparty: r.counterparty || "", contract: r.contract || "", cash_flow_item: a.cash_flow_item || "",
			income_expense_item: a.income_expense_item || "", business_line: a.business_line || "", cash_box: a.cash_box || "", loan: a.loan || "", comment: a.comment || "" });
		apply_kind();
		const default_item = () => {
			if (model.cash_flow_item || !model.kind) return;
			frappe.xcall(BS + "default_cash_flow_item", { kind: model.kind, direction: r.amount > 0 ? "in" : "out" }).then((d) => {
				if (d && d.name && !model.cash_flow_item && state.model === model) { quiet_set(item, d.name); model.cash_flow_item = d.name; }
			});
		};
		default_item();
		$side.find(".bs-kinds").on("click", "button", (e) => {
			const kind = $(e.currentTarget).data("kind");
			if (kind === model.kind) return;
			model.kind = kind;
			model.cash_flow_item = ""; quiet_set(item, "");
			apply_kind(); default_item();
			load_docs();
		});
		$side.find(".bs-new-party").on("click", () => create_party(r, party));
		state.side = { r, model, party, contract };
		load_docs();
	}
	function quiet_set(c, v) {
		// the value without the change event of the control
		c.set_input(v || "");
	}

	function create_party(r, party) {
		frappe.new_doc("Counterparty", {
			counterparty_name: r.party_name,
			counterparty_kind: (r.party_code || "").length === 10 ? "individual" : "legal_entity",
			[(r.party_code || "").length === 10 ? "itn" : "edrpou"]: r.party_code,
			is_customer: r.amount > 0 ? 1 : 0,
			is_supplier: r.amount > 0 ? 0 : 1,
		});
		frappe.show_alert({ message: __("Після збереження контрагента поверніться і виберіть його — або натисніть «Розпізнати»"), indicator: "blue" }, 8);
	}

	// the breakdown by the open documents of the counterparty
	const SETTLEMENT = () => state.ctx.settlement_kinds;
	function load_docs() {
		const side = state.side;
		if (!side) return;
		const { r, model } = side;
		const $b = $side.find(".bs-breakdown");
		if (!SETTLEMENT()[model.kind] || !model.counterparty) { state.docs = null; $b.empty(); return; }
		$b.html(`<div class="bs-lbl">${__("Розшифровка платежу")}</div><div class="bs-docs"><div class="bs-docs-empty"><div class="bs-skel" style="width:60%;margin:auto"></div></div></div>`);
		const token = (state.docs_token = Math.random());
		frappe.xcall(BS + "settlement_documents", { name: r.name, counterparty: model.counterparty, kind: model.kind }).then((d) => {
			if (token !== state.docs_token || state.model !== model) return;
			const refund = ["customer_refund", "supplier_refund"].includes(model.kind);
			state.docs = (d.rows || []).filter((x) => (refund ? x.balance < 0 : x.balance > 0)).map((x) => ({ ...x, balance: Math.abs(x.balance) }));
			state.contract_debts = (d.contract_debts || []).filter((x) => (refund ? x.balance < 0 : x.balance > 0)).map((x) => ({ ...x, balance: Math.abs(x.balance) }));
			if (!model.contract && d.contracts && d.contracts.length === 1) {
				model.contract = d.contracts[0].name;
				quiet_set(side.contract, model.contract);
			}
			if (!model.rows.length && r.suggested_document) {
				const s = state.docs.find((x) => x.document === r.suggested_document);
				if (s) model.rows = [{ contract: s.contract, document_type: s.document_type, document: s.document, amount: Math.min(s.balance, Math.abs(r.amount)) }];
			}
			render_breakdown();
		});
	}
	function render_breakdown() {
		const side = state.side;
		const $b = $side.find(".bs-breakdown");
		if (!side || !state.docs) return;
		const { r, model } = side;
		const total = Math.abs(r.amount);
		const docs = state.docs.filter((x) => !model.contract || x.contract === model.contract || model.rows.some((y) => y.document === x.document));
		// the debts of the contracts settled «by contract» (no document): of the chosen contract only
		const debts = (state.contract_debts || []).filter((x) => !model.contract || x.contract === model.contract);
		const taken = (doc) => model.rows.find((y) => y.document === doc.document && y.document_type === doc.document_type);
		const used = round2(model.rows.filter((y) => y.document).reduce((s, y) => s + (parseFloat(y.amount) || 0), 0));
		const rest = round2(total - used);
		$b.html(`<div class="bs-lbl">${__("Розшифровка платежу")}<span class="sp"></span>
				${docs.length ? `<a class="bs-link bs-fifo" style="text-transform:none;letter-spacing:0;font-size:12px;cursor:pointer">${BS_ICONS.wand} ${__("Розподілити за датами")}</a>` : ""}</div>
			<div class="bs-docs">${docs.length ? docs.map((x) => {
				const t = taken(x);
				return `<div class="bs-doc ${t ? "on" : ""}" data-doc="${esc(x.document)}" data-type="${esc(x.document_type)}">
					<input type="checkbox" ${t ? "checked" : ""}>
					<div style="min-width:0"><div class="t">${esc(x.type_label)} ${esc(x.document)}</div>
					<div class="m">${date(x.date)} · ${__("борг")} ${money(x.balance)}${x.contract_title && !model.contract ? " · " + esc(x.contract_title) : ""}</div></div>
					<input class="amt" inputmode="decimal" value="${t ? format_number(t.amount, null, 2) : ""}" placeholder="0,00"></div>`;
			}).join("") : debts.length ? "" : `<div class="bs-docs-empty">${__("Немає неоплачених документів контрагента — платіж стане авансом")}</div>`}
			${debts.map((x) => `<div class="bs-doc adv"><span></span><div style="min-width:0"><div class="t">${__("Борг за договором")}</div>
				<div class="m">${esc(x.contract_title)}</div></div><div style="text-align:right;font-weight:650">${money(x.balance)}</div></div>`).join("")}
			${rest > 0 && used > 0 || (!docs.length) ? `<div class="bs-doc adv"><span></span><div><div class="t">${debts.length ? __("Оплата за договором") : __("Аванс / без документа")}</div><div class="m">${
				debts.length ? __("погашає борг, понад борг — аванс") : model.contract ? __("за договором") : __("за договором рядка")}</div></div><div style="text-align:right;font-weight:650">${money(rest)}</div></div>` : ""}
			</div>
			${used ? `<div class="bs-rest"><span>${__("Розподілено")} ${money(used)} ${__("з")} ${money(total)}</span>${rest < 0 ? `<b class="bad">${__("Більше за суму рядка на")} ${money(-rest)}</b>` : ""}</div>` : ""}`);
		$b.find(".bs-fifo").on("click", () => {
			let left = total;
			model.rows = [];
			for (const x of docs) {
				if (left <= 0) break;
				const v = round2(Math.min(left, x.balance));
				model.rows.push({ contract: x.contract, document_type: x.document_type, document: x.document, amount: v });
				left = round2(left - v);
			}
			render_breakdown();
		});
		$b.find(".bs-doc[data-doc]").each((_, el) => {
			const $el = $(el);
			const x = docs.find((d) => d.document === $el.data("doc") && d.document_type === $el.data("type"));
			$el.find("input[type=checkbox]").on("change", (e) => {
				model.rows = model.rows.filter((y) => !(y.document === x.document && y.document_type === x.document_type));
				if (e.target.checked) {
					const used_now = model.rows.reduce((s, y) => s + (parseFloat(y.amount) || 0), 0);
					model.rows.push({ contract: x.contract, document_type: x.document_type, document: x.document,
						amount: round2(Math.max(0, Math.min(x.balance, total - used_now))) || x.balance });
				}
				render_breakdown();
			});
			$el.find("input.amt").on("change", (e) => {
				const v = round2(String(e.target.value).replace(/\s/g, "").replace(",", "."));
				model.rows = model.rows.filter((y) => !(y.document === x.document && y.document_type === x.document_type));
				if (v > 0) model.rows.push({ contract: x.contract, document_type: x.document_type, document: x.document, amount: v });
				render_breakdown();
			});
		});
	}

	function allocation_payload() {
		const { r, model } = state.side;
		const total = Math.abs(r.amount);
		let rows = model.rows.filter((y) => y.document && parseFloat(y.amount) > 0).map((y) => ({ ...y, amount: round2(y.amount) }));
		if (rows.length && SETTLEMENT()[model.kind]) {
			const rest = round2(total - rows.reduce((s, y) => s + y.amount, 0));
			if (rest < 0) frappe.throw(__("Розподілено більше за суму рядка"));
			if (rest > 0) rows.push({ contract: model.contract || rows[0].contract, amount: rest });
		} else {
			rows = [];
		}
		return {
			operation_kind: model.kind || null, counterparty: model.counterparty || null, contract: model.contract || null,
			cash_flow_item: model.cash_flow_item || null, income_expense_item: model.income_expense_item || null,
			business_line: model.business_line || null,
			cash_box: model.cash_box || null, loan: model.loan || null, comment: model.comment || null, rows,
		};
	}
	function save_allocation() {
		const { r } = state.side;
		return frappe.xcall(BS + "save_allocation", { name: r.name, allocation: allocation_payload() });
	}
	function next_todo() {
		const rows = visible_rows();
		const i = rows.findIndex((x) => x.key === state.cur);
		const next = rows.slice(i + 1).find(todo) || rows.find(todo);
		return next ? next.key : null;
	}
	function side_action(act) {
		const r = cur_row();
		if (!r) return;
		const after = (title) => (res) => {
			const go_next = act === "create_post" || act === "create" || act === "skip";
			const nk = go_next && !(res && res.errors) ? next_todo() : state.cur;
			return report(title, res).then(() => { if (nk && nk !== state.cur) select(nk, true); else render_side(); });
		};
		const one = [r.source === "document" ? `D:${r.document_type}:${r.document}` : r.name];
		switch (act) {
			case "open": return frappe.set_route("Form", r.document_type, r.document);
			case "post": return frappe.xcall(BS + "post_documents", { names: one }).then(after(__("Проведення")));
			case "unpost": return frappe.xcall(BS + "unpost_documents", { names: one }).then(after(__("Скасування проведення")));
			case "unlink": return frappe.confirm(r.linked ? __("Зняти зв'язок рядка з документом {0}?", [r.document]) : __("Видалити чернетку {0} і повернути рядок до рознесення?", [r.document]),
				() => frappe.xcall(BS + "unlink_documents", { names: one }).then(after(__("Відв'язування"))));
			case "skip": return frappe.xcall(BS + "skip", { names: one }).then(after(__("Пропуск")));
			case "return": return frappe.xcall(BS + "return_lines", { names: one }).then(after(__("Повернення")));
			case "save": return save_allocation().then(() => { frappe.show_alert({ message: __("Рознесення збережено"), indicator: "green" }); return reload(true); });
			case "create":
			case "create_post":
				return save_allocation().then(() => frappe.xcall(BS + "create_documents", { names: one, auto_post: act === "create_post" ? 1 : 0,
					create_counterparties: prefs.create_parties ? 1 : 0 })).then(after(act === "create_post" ? __("Створено і проведено") : __("Створено документ")));
			case "link": return link_dialog(r);
		}
	}
	$side.on("click", "[data-act]", (e) => side_action($(e.currentTarget).data("act")));
	$side.on("click", "[data-nav]", (e) => move(parseInt($(e.currentTarget).data("nav"))));
	$side.on("click", "[data-close]", () => { state.cur = null; render_table(); render_side(); });

	function link_dialog(r) {
		const d = new frappe.ui.Dialog({ title: __("Прив'язати до наявного документа"), size: "large" });
		d.$wrapper.addClass("bs-dlg");
		d.$body.html(`<div class="bs-muted" style="margin-bottom:10px;font-size:12.5px">${__("Документи цього рахунку того ж напряму без рядка виписки, ±7 днів від {0}. Зелена сума — збігається з рядком.", [date(r.date)])}</div>
			<div class="bs-cands"><div class="bs-docs-empty"><div class="bs-skel" style="width:50%;margin:auto"></div></div></div>`);
		d.show();
		frappe.xcall(BS + "candidates", { name: r.name }).then((rows) => {
			const $c = d.$body.find(".bs-cands");
			if (!rows.length) return $c.html(`<div class="bs-docs-empty">${__("Відповідних документів немає")}</div>`);
			$c.html(rows.map((x) => `<div class="bs-cand" data-doc="${esc(x.name)}" data-type="${esc(x.doctype)}">
				<div style="min-width:0"><div class="t">${esc(x.name)} · ${date(x.posting_date)} ${x.docstatus === 1 ? "" : `<span class="bs-tag">${__("чернетка")}</span>`}</div>
				<div class="m">${esc(x.counterparty_title || "—")}${x.kind_label ? " · " + esc(x.kind_label) : ""}</div><div class="m">${esc(x.payment_purpose || "")}</div></div>
				<div class="a ${x.same_amount ? "same" : ""}">${money(x.document_amount)}</div></div>`).join(""));
			$c.on("click", ".bs-cand", (e) => {
				const $e = $(e.currentTarget);
				frappe.xcall(BS + "link_document", { name: r.name, doctype: $e.data("type"), document: $e.data("doc") }).then(() => {
					d.hide();
					frappe.show_alert({ message: __("Рядок прив'язано до {0}", [$e.data("doc")]), indicator: "green" });
					reload(true).then(() => render_side());
				});
			});
		});
	}

	// ---------------------------------------------------------------- the keyboard
	$(document).on("keydown.bank_statement", (e) => {
		if (frappe.get_route_str() !== "bank_statement") return;
		if ($(".modal.show").length) return;
		const typing = $(e.target).is("input, textarea, select, [contenteditable]");
		if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && cur_row() && !cur_row().document && cur_row().source === "line") {
			e.preventDefault();
			side_action(state.ctx.can_post ? "create_post" : "create");
			return;
		}
		if (typing) return;
		if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); move(1); }
		else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); move(-1); }
		else if (e.key === "Escape" && state.cur) { state.cur = null; render_table(); render_side(); }
	});

	// ---------------------------------------------------------------- loading a file
	const $input = $bs.find(".bs-file-input");
	function pick_file() {
		if (!prefs.account) return frappe.msgprint(__("Спершу виберіть рахунок"));
		$input.val("").trigger("click");
	}
	$input.on("change", (e) => { const f = e.target.files[0]; if (f) load_file(f); });
	$bs.find(".bs-upload").on("click", () => pick_file());
	let drag = 0;
	$(wrapper).on("dragenter", (e) => { if (!has_files(e)) return; drag++; $overlay.addClass("on"); e.preventDefault(); });
	$(wrapper).on("dragleave", (e) => { if (!has_files(e)) return; drag = Math.max(0, drag - 1); if (!drag) $overlay.removeClass("on"); });
	$(wrapper).on("dragover", (e) => { if (has_files(e)) e.preventDefault(); });
	$(wrapper).on("drop", (e) => {
		if (!has_files(e)) return;
		e.preventDefault(); drag = 0; $overlay.removeClass("on");
		const f = e.originalEvent.dataTransfer.files[0];
		if (!prefs.account) return frappe.msgprint(__("Спершу виберіть рахунок"));
		if (f) load_file(f);
	});
	function has_files(e) {
		const dt = e.originalEvent && e.originalEvent.dataTransfer;
		return dt && Array.from(dt.types || []).includes("Files");
	}

	function upload(file) {
		const fd = new FormData();
		fd.append("file", file, file.name);
		fd.append("is_private", 1);
		fd.append("folder", "Home/Attachments");
		return fetch("/api/method/upload_file", { method: "POST", headers: { "X-Frappe-CSRF-Token": frappe.csrf_token, Accept: "application/json" }, body: fd })
			.then((r) => r.json().then((j) => {
				if (!r.ok || !j.message) throw new Error((j._server_messages && JSON.parse(JSON.parse(j._server_messages)[0]).message) || __("Не вдалося завантажити файл"));
				return j.message.file_url;
			}));
	}

	function load_file(file) {
		const d = new frappe.ui.Dialog({ title: __("Завантаження виписки"), size: "extra-large" });
		d.$wrapper.addClass("bs-dlg");
		const st = { file_url: null, preview: null, mapping: null, account: prefs.account };
		d.$body.html(`<div class="bs-file">${BS_ICONS.doc}<b>${esc(file.name)}</b><span class="bs-muted">${(file.size / 1024).toFixed(1)} KB</span></div>
			<div class="bs-load-body"><div class="bs-docs-empty"><div class="bs-skel" style="width:45%;margin:auto"></div><div style="margin-top:8px">${__("Читаю файл…")}</div></div></div>`);
		d.set_primary_action(__("Завантажити"), () => do_import());
		d.get_primary_btn().prop("disabled", true);
		d.show();
		const fail = (err) => {
			const msg = (err && (err.message || err)) || __("Помилка");
			d.$body.find(".bs-load-body").html(`<div class="bs-note bad">${BS_ICONS.alert}<div>${esc(String(msg).replace(/<[^>]+>/g, ""))}</div></div>`);
			d.get_primary_btn().prop("disabled", true);
		};
		const preview = () => frappe.call({ method: BS + "preview_file", args: { bank_account: st.account, file_url: st.file_url, mapping: st.mapping }, error_msg: null })
			.then((r) => show(r.message), (e) => fail(e && e.responseJSON && e.responseJSON._server_messages ? JSON.parse(JSON.parse(e.responseJSON._server_messages)[0]).message : e));
		upload(file).then((url) => { st.file_url = url; return preview(); }).catch(fail);

		function show(p) {
			st.preview = p;
			if (p.mapping) st.mapping = p.mapping;
			const $b = d.$body.find(".bs-load-body").empty();
			$b.append(`<div class="bs-file" style="margin-top:-4px"><span class="bs-fmt">${esc(p.format_label)}</span>
				${p.account_title ? `<span>${__("Рахунок")}: <b>${esc(p.account_title)}</b></span>` : ""}${p.file_iban ? `<span class="bs-muted">${esc(p.file_iban)}</span>` : ""}</div>`);
			if (p.account_changed) $b.append(`<div class="bs-note">${BS_ICONS.info}<div>${__("Рахунок визначено за файлом — виписку буде завантажено на нього, а не на вибраний.")}</div></div>`);
			for (const w of p.warnings || []) $b.append(`<div class="bs-note warn">${BS_ICONS.alert}<div>${esc(w)}</div></div>`);
			if (p.headers) render_mapping($b, p);
			if (p.needs_mapping) {
				$b.append(`<div class="bs-note warn">${BS_ICONS.alert}<div>${__("Не вдалося самостійно визначити колонки дати й суми. Вкажіть їх — HiveFirm запам'ятає це для рахунку.")}</div></div>`);
				d.get_primary_btn().prop("disabled", true);
				return;
			}
			st.account = p.account;
			$b.append(`<div class="bs-sum">
				<div><div class="l">${__("Період")}</div><div class="v" style="font-size:14px">${date(p.period_from)} – ${date(p.period_to)}</div></div>
				<div><div class="l">${__("Рядків")}</div><div class="v">${p.new_count}${p.duplicates ? ` <span class="bs-muted" style="font-size:12px;font-weight:550">+ ${p.duplicates} ${__("вже є")}</span>` : ""}</div></div>
				<div><div class="l">${__("Надходження")}</div><div class="v bs-in">+${money(p.receipts)}</div></div>
				<div><div class="l">${__("Списання")}</div><div class="v bs-out">−${money(p.payments)}</div></div></div>`);
			if (p.rows.some((x) => x.future)) $b.append(`<div class="bs-note bad">${BS_ICONS.alert}<div>${__("У файлі є операції з майбутньою датою — їх буде пропущено з помилкою.")}</div></div>`);
			$b.append(`<div class="bs-prev"><table><thead><tr><th>${__("Дата")}</th><th style="text-align:right">${__("Сума")}</th><th>${__("Контрагент")}</th><th>${__("Код")}</th><th>${__("Призначення")}</th></tr></thead><tbody>${
				p.rows.map((x) => `<tr class="${x.duplicate ? "dup" : ""}" title="${x.duplicate ? __("Вже завантажено") : ""}"><td>${date(x.date)}</td>
					<td class="r ${x.amount > 0 ? "bs-in" : "bs-out"}">${signed(x.amount)}</td><td>${esc(x.party_name)}</td><td>${esc(x.party_code)}</td>
					<td class="p" title="${esc(x.purpose)}">${esc(x.purpose)}</td></tr>`).join("")}</tbody></table></div>`);
			const sw = (key, label, disabled) => `<label class="bs-switch"><input type="checkbox" data-opt="${key}" ${prefs[key] ? "checked" : ""} ${disabled ? "disabled" : ""}><i></i>${label}</label>`;
			$b.append(`<div class="bs-opts">
				${sw("create_docs", __("Одразу створити документи для розпізнаних рядків"))}
				${state.ctx.can_post ? sw("auto_post", __("…і провести їх")) : ""}
				${state.ctx.can_create_counterparties ? sw("create_parties", __("Створювати нових контрагентів за ЄДРПОУ / ІПН з виписки")) : ""}</div>`);
			$b.find("[data-opt]").on("change", (e) => { prefs[$(e.target).data("opt")] = e.target.checked ? 1 : 0; save_prefs(); });
			d.set_primary_action(p.new_count ? __("Завантажити: нових рядків {0}", [p.new_count]) : __("Нових рядків немає"), () => do_import());
			d.get_primary_btn().prop("disabled", !p.new_count);
		}
		function render_mapping($b, p) {
			const used = Object.entries(st.mapping || {});
			const col_of = (field) => (used.find(([, f]) => f === field) || [])[0] || "";
			const $m = $(`<details ${p.needs_mapping ? "open" : ""} style="margin-bottom:12px"><summary style="cursor:pointer;font-size:12.5px;font-weight:600;margin-bottom:8px">${__("Колонки файлу")}</summary><div class="bs-map"></div></details>`).appendTo($b);
			const $grid = $m.find(".bs-map");
			for (const f of p.fields) {
				$grid.append(`<div>${esc(f.label)}</div><select class="form-control" data-field="${f.value}"><option value="">—</option>${p.headers.map((h) =>
					`<option value="${esc(h)}" ${col_of(f.value) === h ? "selected" : ""}>${esc(h)}</option>`).join("")}</select>`);
			}
			$grid.append(`<div></div><div><button class="btn btn-default btn-xs bs-apply">${__("Застосувати")}</button></div>`);
			$grid.find(".bs-apply").on("click", () => {
				const mapping = {};
				$grid.find("select").each((_, s) => { if (s.value) mapping[s.value] = $(s).data("field"); });
				st.mapping = mapping;
				d.$body.find(".bs-load-body").html(`<div class="bs-docs-empty"><div class="bs-skel" style="width:45%;margin:auto"></div></div>`);
				preview();
			});
		}
		function do_import() {
			d.get_primary_btn().prop("disabled", true).text(__("Завантажую…"));
			frappe.call({ method: BS + "import_file", freeze: true, freeze_message: __("Завантаження і розпізнавання…"),
				args: { bank_account: st.account, file_url: st.file_url, mapping: st.mapping, create_documents: prefs.create_docs,
					auto_post: prefs.create_docs && prefs.auto_post ? 1 : 0, create_counterparties: prefs.create_parties } })
				.then((r) => {
					d.hide();
					done_summary(r.message);
					if (st.account !== prefs.account) { prefs.account = st.account; save_prefs(); render_accounts(); }
					const p = st.preview;
					if (p.period_from && p.period_to && (p.period_from < from.get_value() || p.period_to > to.get_value())) {
						quiet = true;
						$quick.find(".bs-chip").removeClass("on"); prefs.quick = ""; save_prefs();
						Promise.all([from.set_value(p.period_from), to.set_value(p.period_to)]).then(() => { quiet = false; prefs.view = "todo"; render_seg(); reload(); });
					} else {
						prefs.view = "todo";
						reload();
					}
				}, () => d.get_primary_btn().prop("disabled", false).text(__("Завантажити")));
		}
	}
	function done_summary(r) {
		r = r || {};
		const parts = [
			`${__("Завантажено рядків")}: <b>${r.loaded || 0}</b>`,
			r.skipped_duplicates ? `${__("вже були")}: ${r.skipped_duplicates}` : "",
			r.recognized ? `${__("розпізнано")}: <b>${r.recognized}</b>` : "",
			r.linked ? `${__("прив'язано до наявних документів")}: <b>${r.linked}</b>` : "",
			r.created_documents ? `${__("створено документів")}: <b>${r.created_documents}</b>` : "",
		].filter(Boolean);
		if (r.errors) {
			frappe.msgprint({ title: __("Виписку завантажено з помилками"), indicator: "orange",
				message: parts.join("<br>") + `<br><br>${__("Помилок")}: ${r.errors}<br>` + (r.problems || []).slice(0, 20).map((p) =>
					`<div>${p.row ? `<b>${esc(p.row)}</b>: ` : ""}${esc(p.message)}</div>`).join("") });
		} else {
			frappe.show_alert({ message: parts.join(" · "), indicator: "green" }, 8);
		}
	}

	// ---------------------------------------------------------------- the bank API
	$bs.find(".bs-settings").on("click", () => {
		const a = account();
		if (!a) return frappe.msgprint(__("Спершу виберіть рахунок"));
		const d = new frappe.ui.Dialog({
			title: __("Обмін з банком через API — {0}", [a.bank_title || a.title]),
			fields: [
				{ fieldtype: "HTML", options: `<div class="bs-muted" style="font-size:12.5px;margin-bottom:8px">${__("Виписку можна отримувати прямо з банку, без файлу. ПриватБанк: токен «Автоклієнта» з Приват24 для бізнесу (Інтеграція → API). Монобанк: токен з api.monobank.ua.")}</div>` },
				{ fieldname: "statement_format", fieldtype: "Select", label: __("Банк"), reqd: 1, default: a.api ? a.statement_format : "privat24",
					options: [{ value: "privat24", label: __("ПриватБанк (Автоклієнт)") }, { value: "monobank", label: __("Монобанк") }] },
				{ fieldname: "token", fieldtype: "Password", label: __("Токен доступу"), description: a.has_token ? __("Токен уже збережено — залиште порожнім, щоб не змінювати") : "" },
			],
			primary_action_label: __("Зберегти"),
			primary_action: (v) => frappe.xcall(BS + "save_bank_settings", { bank_account: a.name, statement_format: v.statement_format, token: v.token || null })
				.then(() => { d.hide(); frappe.show_alert({ message: __("Обмін через API налаштовано"), indicator: "green" }); return load_context(); }),
		});
		d.show();
	});
	$bs.find(".bs-fetch").on("click", () => {
		const a = account();
		const d = new frappe.ui.Dialog({
			title: __("Отримати виписку з банку"),
			fields: [
				{ fieldname: "date_from", fieldtype: "Date", label: __("З"), reqd: 1, default: from.get_value() },
				{ fieldname: "cb", fieldtype: "Column Break" },
				{ fieldname: "date_to", fieldtype: "Date", label: __("По"), reqd: 1, default: to.get_value() > state.ctx.today ? state.ctx.today : to.get_value() },
				{ fieldname: "sb", fieldtype: "Section Break" },
				{ fieldname: "create_docs", fieldtype: "Check", label: __("Одразу створити документи для розпізнаних рядків"), default: prefs.create_docs },
				{ fieldname: "auto_post", fieldtype: "Check", label: __("…і провести їх"), default: prefs.auto_post, hidden: !state.ctx.can_post },
			],
			primary_action_label: __("Отримати"),
			primary_action: (v) => {
				prefs.create_docs = v.create_docs; prefs.auto_post = v.auto_post; save_prefs();
				frappe.call({ method: BS + "fetch_from_bank", freeze: true, freeze_message: __("Звертаюся до банку…"),
					args: { bank_account: a.name, date_from: v.date_from, date_to: v.date_to, create_documents: v.create_docs,
						auto_post: v.create_docs && v.auto_post ? 1 : 0, create_counterparties: prefs.create_parties } })
					.then((r) => { d.hide(); done_summary(r.message); reload(); });
			},
		});
		d.show();
	});

	// ---------------------------------------------------------------- a line by hand
	$bs.find(".bs-add").on("click", () => {
		const a = account();
		if (!a) return frappe.msgprint(__("Спершу виберіть рахунок"));
		const d = new frappe.ui.Dialog({
			title: __("Рядок виписки вручну"),
			fields: [
				{ fieldname: "direction", fieldtype: "Select", label: __("Операція"), reqd: 1, default: "out",
					options: [{ value: "in", label: __("Надходження") }, { value: "out", label: __("Списання") }] },
				{ fieldname: "operation_date", fieldtype: "Date", label: __("Дата"), reqd: 1, default: to.get_value() > state.ctx.today ? state.ctx.today : to.get_value() },
				{ fieldname: "amount", fieldtype: "Currency", label: __("Сума"), reqd: 1 },
				{ fieldname: "cb", fieldtype: "Column Break" },
				{ fieldname: "counterparty", fieldtype: "Link", options: "Counterparty", label: __("Контрагент"), get_query: () => ({ filters: { is_group: 0, deletion_mark: 0 } }) },
				{ fieldname: "counterparty_name", fieldtype: "Data", label: __("Або назва з виписки"), depends_on: "eval:!doc.counterparty" },
				{ fieldname: "bank_document_number", fieldtype: "Data", label: __("Номер документа банку") },
				{ fieldname: "sb", fieldtype: "Section Break" },
				{ fieldname: "payment_purpose", fieldtype: "Small Text", label: __("Призначення платежу") },
			],
			primary_action_label: __("Додати"),
			primary_action: (v) => {
				const amount = Math.abs(v.amount || 0) * (v.direction === "in" ? 1 : -1);
				frappe.xcall(BS + "add_line", { bank_account: a.name, operation_date: v.operation_date, amount, counterparty: v.counterparty || null,
					counterparty_name: v.counterparty_name || null, bank_document_number: v.bank_document_number || null, payment_purpose: v.payment_purpose || null })
					.then((name) => { d.hide(); state.cur = "L:" + name; prefs.view = "todo"; render_seg(); reload(); });
			},
		});
		d.show();
	});
	$bs.find(".bs-recognize-all").on("click", () => {
		const rows = state.rows.filter((r) => r.line_state === "new");
		if (!rows.length) return frappe.show_alert({ message: __("Нерозпізнаних рядків немає"), indicator: "blue" });
		run("recognize", rows);
	});
	$bs.find(".bs-reload").on("click", () => load_context().then(() => reload()));

	// ---------------------------------------------------------------- start
	function render() {
		render_kpis(); render_seg(); render_table(); render_bulk(); render_side();
	}
	function load_context() {
		return frappe.xcall(BS + "context").then((ctx) => {
			state.ctx = ctx;
			const orgs = ctx.organizations.map((o) => o.name);
			if (!orgs.includes(prefs.org)) prefs.org = orgs[0] || "";
			save_prefs();
			quiet_set(org, prefs.org);
			render_accounts();
		});
	}
	load_context().then(() => set_quick(prefs.quick || "month", true).then(() => {
		if (!prefs.quick) set_quick("month", true);
		return reload();
	}));
	beeone_app.bank_statement.reload = () => reload(true);
};

frappe.pages["bank_statement"].on_page_show = function () {
	if (beeone_app.bank_statement.reload) beeone_app.bank_statement.reload();
};
