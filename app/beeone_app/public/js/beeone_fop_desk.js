// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

/**
 * Simple mode of the sole proprietor (T-2904): the pages of the mode open on the whole screen, not as a window over the
 * desktop. The shell has no flag «full screen» of a page, so a new window of such a page is maximized with the shell's
 * own toggle_max (one maximized window makes the whole desk maximized, as the user's button does); core is not changed.
 *
 * The desktop of the mode is the home screen «Мій ФОП» (#fop-home): the shell renders its desktop as usual, this file
 * puts the home screen beside it and beeone_fop_desk.css hides the shell's greeting, tiles and widgets — only in the mode
 * (the class bo-fop-desk of the body). The figures come in one call: beeone_app.company.fop_home.get_home.
 */
(function () {
	"use strict";

	const PAGES = ["fop-invoice", "fop-income", "fop-taxes", "fop-reports", "fop-bank", "fop-settings", "fop-notifications"];
	const MONTHS = ["січ", "лют", "бер", "кві", "тра", "чер", "лип", "сер", "вер", "жов", "лис", "гру"];
	const MONTHS_OF = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"];
	const WEEKDAYS = ["неділя", "понеділок", "вівторок", "середа", "четвер", "пʼятниця", "субота"];

	const active = () => !!(window.frappe && frappe.boot && frappe.boot.beeone_fop_mode);
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const icon = (name) => (window.beeone && beeone.ui && beeone.ui.icon ? beeone.ui.icon(name) : "");
	const SYMBOL = { UAH: "₴", USD: "$", EUR: "€", PLN: "zł", GBP: "£" };
	const num = (v, digits = 2) => new Intl.NumberFormat("uk-UA", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v || 0);
	const money = (v, cur) => (cur && cur !== "UAH" ? `${SYMBOL[cur] || cur} ${num(v)}` : `${num(v)} ₴`);
	const short_money = (v) => (Math.abs(v) >= 1e6 ? `${num(v / 1e6, 1)} млн` : Math.abs(v) >= 1e3 ? `${num(v / 1e3, 0)} тис` : num(v, 0));
	const day = (s) => new Date(String(s).slice(0, 10) + "T00:00:00");
	const nice_date = (s) => { const d = day(s); return `${d.getDate()} ${MONTHS_OF[d.getMonth()]}`; };
	const days_to = (s, today) => Math.round((day(s) - day(today)) / 864e5);
	const in_days = (n) => (n < 0 ? `прострочено на ${-n} дн.` : n === 0 ? "сьогодні" : n === 1 ? "завтра" : `через ${n} дн.`);
	const initials = (name) => String(name || "?").replace(/^(ТОВ|ФОП|ПП|ПрАТ|АТ)\s*/i, "").replace(/[«»"']/g, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
	// a link of the home screen: a route, optionally with route options ({name: …} of an invoice)
	const go = (route, options) => `data-fop-go="${esc(JSON.stringify(options ? { route, options } : route))}"`;

	// «Додати в календар»: an .ics file of one all-day event, any calendar (Google, Apple, Outlook) opens it
	function ics(title, date, text) {
		const d = String(date).slice(0, 10).replace(/-/g, "");
		const next = new Date(String(date).slice(0, 10) + "T00:00:00");
		next.setDate(next.getDate() + 1);
		const d2 = `${next.getFullYear()}${String(next.getMonth() + 1).padStart(2, "0")}${String(next.getDate()).padStart(2, "0")}`;
		const clean = (v) => String(v || "").replace(/[\\;,]/g, (c) => "\\" + c).replace(/\n/g, "\\n");
		const body = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//BeeOne//FOP//UK", "BEGIN:VEVENT", `UID:${d}-${Math.random().toString(36).slice(2)}@beeone`,
			`DTSTAMP:${new Date().toISOString().replace(/[-:]/g, "").slice(0, 15)}Z`, `DTSTART;VALUE=DATE:${d}`, `DTEND;VALUE=DATE:${d2}`,
			`SUMMARY:${clean(title)}`, `DESCRIPTION:${clean(text)}`, "BEGIN:VALARM", "TRIGGER:-P3D", "ACTION:DISPLAY", `DESCRIPTION:${clean(title)}`, "END:VALARM",
			"END:VEVENT", "END:VCALENDAR"].join("\r\n");
		const a = document.createElement("a");
		a.href = URL.createObjectURL(new Blob([body], { type: "text/calendar;charset=utf-8" }));
		a.download = `${title}.ics`;
		document.body.appendChild(a);
		a.click();
		setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
	}
	window.beeone_fop = Object.assign(window.beeone_fop || {}, { ics });
	const cal = (title, date, text) => `<button class="fop-icon-btn" title="Додати в календар (нагадає за 3 дні)" data-fop-ics="${esc(JSON.stringify([title, date, text || ""]))}">${icon("calendar")}</button>`;

	function maximize(el) {
		const key = el.dataset && el.dataset.key;
		const shell = window.beeone && beeone.shell && beeone.shell.windows;
		if (!key || !shell || !PAGES.includes(key)) return;
		const win = shell.wins && shell.wins.map.get(key);
		if (win && win.state === "normal") shell.toggle_max(key);
	}

	// ------------------------------------------------------------------ the home screen «Мій ФОП»

	function greeting() {
		const h = new Date().getHours();
		// the name of the boot (fop_mode.boot: the proprietor when the owner is named after the company of the signup)
		const info = frappe.user_info ? frappe.user_info(frappe.session.user) : null;
		const name = ((info && info.fullname) || frappe.session.user_fullname || "").split(" ")[0];
		// T-3100: the shared demo user is «Демо BeeOne» and a cloud owner may be named after the product: not a person's name
		const generic = ["administrator", "guest", "beeone", "демо", "demo", "власник"].includes(name.toLowerCase());
		const hello = h < 5 ? "Доброї ночі" : h < 12 ? "Доброго ранку" : h < 18 ? "Доброго дня" : "Доброго вечора";
		return name && !generic ? `${hello}, ${name}` : hello;
	}

	function card(cls, title, body, action) {
		return `<section class="fop-card ${cls}"><header class="fop-card-h"><h3>${esc(title)}</h3>${action || ""}</header>${body}</section>`;
	}

	function income_card(d) {
		if (!d) return card("fop-c-income", "Дохід", '<p class="fop-muted">Доходів ще немає — додайте перший або підключіть банк.</p>');
		const max = Math.max(1, ...d.months);
		const now = d.month - 1;
		const bars = d.months.map((v, i) => `<div class="fop-bar${i === now ? " is-now" : ""}${i > now ? " is-future" : ""}" title="${esc(MONTHS[i] + ": " + money(v))}">
			<i style="--h:${Math.max(3, (v / max) * 100)}%"></i><span>${MONTHS[i]}</span></div>`).join("");
		const change = d.change == null ? "" : `<span class="fop-chip is-${d.change >= 0 ? "up" : "down"}">${d.change >= 0 ? "▲" : "▼"} ${num(Math.abs(d.change), 1)} %</span><span class="fop-muted">до минулого кварталу</span>`;
		return card("fop-c-income", "Дохід",
			`<div class="fop-kpi"><span class="fop-kpi-label">${esc(d.quarter_label)}</span><b class="fop-kpi-value">${esc(money(d.quarter))}</b><div class="fop-kpi-sub">${change}</div></div>
			<div class="fop-bars" aria-hidden="true">${bars}</div>
			<footer class="fop-card-f"><span>${esc(d.year_label)}: <b>${esc(money(d.year))}</b></span><span>Минулий квартал: <b>${esc(money(d.previous))}</b></span></footer>`,
			`<button class="fop-link" ${go(["fop-income"])}>Усі доходи ${icon("chevron")}</button>`);
	}

	function limit_card(d) {
		if (!d) return card("fop-c-limit", "Ліміт доходу", '<p class="fop-muted">Ліміт зʼявиться, коли буде облікова політика ФОП.</p>');
		const share = Math.min(100, d.share || 0);
		return card(`fop-c-limit is-${esc(d.level || "ok")}`, `Ліміт · ${d.year_label}`,
			`<div class="fop-ring" style="--p:${share}"><div><b>${esc(num(d.share || 0, 1))}%</b><span>використано</span></div></div>
			<dl class="fop-dl"><div><dt>Дохід</dt><dd>${esc(short_money(d.income))} ₴</dd></div><div><dt>Ліміт</dt><dd>${esc(short_money(d.limit))} ₴</dd></div><div><dt>Залишок</dt><dd class="is-good">${esc(short_money(d.left))} ₴</dd></div></dl>
			<p class="fop-hint">${esc(d.level === "ok" ? "Запас великий — можна працювати спокійно." : d.hint)}</p>`);
	}

	function taxes_card(d, today) {
		if (!d)
			return card("fop-c-taxes is-clear", "Податки",
				`<div class="fop-done">${icon("check")}<div><b>Усе сплачено</b><span>Нових податків до сплати немає</span></div></div>`,
				`<button class="fop-link" ${go(["fop-taxes"])}>Відкрити ${icon("chevron")}</button>`);
		const next = d.items[0];
		const left = days_to(next.deadline, today);
		const rows = d.items.map((r) => `<li class="${r.overdue ? "is-bad" : ""}"><span>${esc(r.label)} <small>${esc(r.period)}</small></span><b>${esc(money(r.amount))}</b><small>до ${esc(nice_date(r.deadline))}</small></li>`).join("");
		return card(`fop-c-taxes${left < 0 ? " is-bad" : left <= 7 ? " is-soon" : ""}`, "Податки",
			`<div class="fop-kpi"><span class="fop-kpi-label">До сплати</span><b class="fop-kpi-value">${esc(money(d.total))}</b><div class="fop-kpi-sub"><span class="fop-chip is-${left < 0 ? "bad" : left <= 7 ? "warn" : "plan"}">${icon("clock")} ${esc(in_days(left))}</span></div></div>
			<ul class="fop-list">${rows}</ul>
			<button class="fop-btn fop-btn--primary fop-btn--block" ${go(["fop-taxes"])}>Сплатити</button>`);
	}

	function report_card(d, today) {
		if (!d)
			return card("fop-c-report is-clear", "Звітність",
				`<div class="fop-done">${icon("check")}<div><b>Звітів найближчим часом немає</b><span>Ми нагадаємо заздалегідь</span></div></div>`,
				`<button class="fop-link" ${go(["fop-reports"])}>Відкрити ${icon("chevron")}</button>`);
		const left = days_to(d.deadline, today);
		if (d.state === "not_created" && !d.period)
			return card("fop-c-report is-promo", "Звітність",
				`<div class="fop-promo">${icon("clipboard")}<div><b>${esc(d.title)}</b><span>Вкажіть ключ КЕП і податкову — декларації подаватимуться звідси в один клік.</span></div></div>
				<button class="fop-btn fop-btn--primary fop-btn--block" ${go(["fop-reports"])}>Налаштувати</button>`);
		const tone = { accepted: "good", sent: "plan", rejected: "bad", expired: "bad" }[d.state] || (left <= 7 ? "warn" : "plan");
		return card(`fop-c-report is-${tone}`, "Найближчий звіт",
			`<div class="fop-report"><div class="fop-cal"><span>${esc(MONTHS[day(d.deadline).getMonth()])}</span><b>${day(d.deadline).getDate()}</b></div>
			<div><b class="fop-report-title" title="${esc(d.title)}">${esc(d.title)}</b><span class="fop-muted">${esc(d.period)}</span>
			<div class="fop-report-chips"><span class="fop-chip is-${tone}">${esc(d.state_label)}</span><span class="fop-chip is-none">${esc(in_days(left))}</span></div></div></div>
			<button class="fop-btn fop-btn--block fop-btn--primary" ${go(["fop-reports"], { open: 1 })}>${["accepted", "sent"].includes(d.state) ? "Перейти до звітів" : "Подати декларацію"}</button>`);
	}

	function bank_card(d) {
		if (d && d.connected)
			return card("fop-c-bank is-clear", "Банк", `<div class="fop-done">${icon("check")}<div><b>Банк підключено</b><span>Надходження зʼявляються самі</span></div></div>`);
		return card("fop-c-bank is-promo", "Банк",
			`<div class="fop-promo">${icon("landmark")}<div><b>Підключіть банк</b><span>Надходження потраплять у книгу доходів автоматично — без ручного введення.</span></div></div>
			<button class="fop-btn fop-btn--primary fop-btn--block" ${go(["fop-bank"])}>Підключити за 1 хвилину</button>`);
	}

	function receipts_card(d) {
		const items = (d && d.items) || [];
		const rows = items.slice(0, 6).map((r) => `<li><span class="fop-ava">${esc(initials(r.from))}</span><span class="fop-li-main"><b>${esc(r.from || "Без контрагента")}</b><small>${esc(nice_date(r.date))}</small></span>
			<span class="fop-li-end"><b class="${r.income ? "is-good" : ""}">${r.income ? "+" : ""}${esc(money(r.amount))}</b><small>${r.income ? "дохід" : "не дохід"}</small></span></li>`).join("");
		return card("fop-c-receipts", "Останні надходження", rows ? `<ul class="fop-feed">${rows}</ul>` : '<p class="fop-muted">Надходжень ще немає.</p>',
			`<button class="fop-link" ${go(["fop-income"])}>Усі ${icon("chevron")}</button>`);
	}

	function invoices_card(d) {
		const items = (d && d.items) || [];
		const tone = (s) => (/оплачен/i.test(s) && !/не/i.test(s) ? "good" : /частк/i.test(s) ? "warn" : /простроч/i.test(s) ? "bad" : "plan");
		const rows = items.map((r) => `<li ${go(["fop-invoice"], { name: r.name })}><span class="fop-ava is-doc">${icon("receipt")}</span><span class="fop-li-main"><b>${esc(r.client)}</b><small>№ ${esc(String(r.number).replace(/^0+/, ""))} · ${esc(nice_date(r.date))}</small></span>
			<span class="fop-li-end"><b>${esc(money(r.amount, r.currency))}</b><span class="fop-chip is-${tone(r.status)}">${esc(r.status)}</span></span></li>`).join("");
		return card("fop-c-invoices", "Рахунки",
			rows ? `<ul class="fop-feed is-click">${rows}</ul>` : `<div class="fop-empty-cta"><p class="fop-muted">Ви ще не виставляли рахунків.</p><button class="fop-btn fop-btn--primary" ${go(["fop-invoice"])}>Виставити перший</button></div>`,
			`<button class="fop-link" ${go(["fop-invoice"], { list: 1 })}>Усі ${icon("chevron")}</button>`);
	}

	// T-3100: only the open steps are numbered (1, 2, 3 …); the done ones are one compact line of ticks below them
	function tasks_card(list) {
		if (!list || !list.length) return "";
		const open = list.filter((t) => t.state !== "done");
		const done = list.filter((t) => t.state === "done" && t.key !== "ok");
		const final = list.find((t) => t.key === "ok" && t.state === "done");
		const steps = open.map((t, i) => {
			const mark = t.state === "bad" ? "!" : String(i + 1);
			const action = t.cta ? `<button class="fop-btn fop-btn--sm ${t.state === "bad" ? "fop-btn--danger" : "fop-btn--primary"}" ${go(t.route, t.key === "report" ? { open: 1 } : undefined)}>${esc(t.cta)}</button>` : "";
			return `<li class="fop-step-i is-${esc(t.state)}"><span class="fop-step-n">${mark}</span>
				<div class="fop-step-b"><b>${esc(t.title)}</b><small>${esc(t.text)}</small></div>
				<div class="fop-step-a">${t.deadline ? cal(`${t.title} (BeeOne)`, t.deadline, t.text) : ""}${action}</div></li>`;
		}).join("");
		const ticks = done.map((t) => `<li class="fop-done-i" title="${esc(t.text)}" ${go(t.route)}>${icon("check")}<span>${esc(t.title)}</span></li>`).join("");
		const all_ok = final ? `<div class="fop-all-ok">${icon("check")}<div><b>${esc(final.title)}</b><span>${esc(final.text)}</span></div></div>` : "";
		return `<section class="fop-card fop-tasks"><header class="fop-card-h"><h3>Що зробити зараз</h3>
			<span class="fop-chip is-${open.length ? "warn" : "good"}">${open.length ? `залишилось ${open.length}` : "усе зроблено"}</span></header>
			${all_ok}${steps ? `<ol class="fop-steps">${steps}</ol>` : ""}${ticks ? `<ul class="fop-done-row">${ticks}</ul>` : ""}</section>`;
	}

	function render_home(el, h) {
		if (!h || h.empty) {
			el.innerHTML = `<div class="fop-home-in"><header class="fop-hero"><div><h1>${esc(greeting())}</h1><p class="fop-muted">Вкажіть організацію ФОП у налаштуваннях, щоб побачити свої цифри.</p></div></header></div>`;
			return;
		}
		const today = h.today;
		const d = day(today);
		const org = h.organization || {};
		el.innerHTML = `<div class="fop-home-in">
			<header class="fop-hero">
				<div class="fop-hero-text">
					<span class="fop-date">${esc(WEEKDAYS[d.getDay()])}, ${d.getDate()} ${esc(MONTHS_OF[d.getMonth()])}</span>
					<h1>${esc(greeting())}</h1>
					<div class="fop-org"><b>${esc(org.title || "")}</b>${org.regime ? `<span class="fop-chip is-plan">Єдиний податок · ${esc(org.regime)}</span>` : ""}</div>
				</div>
				${document.querySelector("#bo-demo .bo-demo-cta") ? `<button class="fop-demo-cta" data-fop-demo="1">${icon("sparkle")}<span>Це демо · Спробувати у своїй хмарі</span></button>` : ""}
				<div class="fop-hero-actions">
					<button class="fop-btn fop-btn--lg" ${go(["fop-income"], { add: 1 })}>${icon("plus")}<span>Додати дохід</span></button>
					<button class="fop-btn fop-btn--lg fop-btn--primary" ${go(["fop-invoice"])}>${icon("receipt")}<span>Виставити рахунок</span></button>
				</div>
			</header>
			${tasks_card(h.tasks)}
			<div class="fop-grid">
				${income_card(h.income)}
				${limit_card(h.limit)}
				${taxes_card(h.due, today)}
				${report_card(h.report, today)}
				${bank_card(h.bank)}
				${receipts_card(h.receipts)}
				${invoices_card(h.invoices)}
			</div></div>`;
	}

	let loading = false;
	let last = null;

	function refresh(el) {
		if (loading) return;
		loading = true;
		frappe
			.xcall("beeone_app.company.fop_home.get_home")
			.then((h) => { last = h; render_home(el, h); })
			.catch(() => {})
			.finally(() => (loading = false));
	}

	// the shell re-renders #bo-desk-bg (innerHTML): the home screen is put back each time, with the last figures at once
	function mount() {
		const host = document.getElementById("bo-desk-bg");
		if (!host) return;
		let el = host.querySelector("#fop-home");
		if (!el) {
			el = document.createElement("div");
			el.id = "fop-home";
			host.prepend(el);
			if (last) render_home(el, last);
			refresh(el);
		}
	}

	// a phone: the task bar becomes the tab bar of the mode (as an app): the home screen, income, invoice, taxes, the menu
	const TABS = [
		["home", "Головна", "dashboard", null],
		["fop-income", "Доходи", "coins", ["fop-income"]],
		["fop-invoice", "Рахунок", "receipt", ["fop-invoice"]],
		["fop-taxes", "Податки", "percent", ["fop-taxes"]],
		["more", "Ще", "menu", null],
	];

	function tabs() {
		const bar = document.getElementById("bo-task");
		if (!bar || bar.querySelector(".fop-tabs")) return;
		const nav = document.createElement("nav");
		nav.className = "fop-tabs";
		nav.innerHTML = TABS.map(([key, label, ic, route]) =>
			`<button type="button" data-tab="${key}" ${route ? go(route) : ""}>${icon(ic)}<span>${esc(label)}</span></button>`).join("");
		// a tap = mousedown, then click. The shell closes the open menu on the mousedown outside of it, so the state is
		// read before that (capture on the bar); otherwise the click of «Ще» would open the menu again at once
		const menu_open = () => { const m = bar.querySelector(".bo-task-menu"); return !!m && m.getAttribute("aria-expanded") === "true"; };
		let was_open = null;
		nav.addEventListener("mousedown", () => { was_open = menu_open(); }, true);
		nav.addEventListener("click", (e) => {
			const b = e.target.closest("[data-tab]");
			if (!b) return;
			const open = was_open === null ? menu_open() : was_open;
			was_open = null;
			const m = bar.querySelector(".bo-task-menu");
			if (b.dataset.tab === "more") {
				// the second tap closes; the shell has already closed it on the mousedown, a keyboard click closes here
				if (open) { if (menu_open() && beeone.shell.close_panel) beeone.shell.close_panel(); }
				else if (m) m.click();
				return;
			}
			if (open && beeone.shell.close_panel) beeone.shell.close_panel(); // another tab: close the menu and go
			if (b.dataset.tab === "home") beeone.shell.windows.show_desktop({ only: true });
		});
		// the menu lies over the desk down to the tab bar, not over the tabs (the bar is higher than the usual task bar)
		const sync_h = () => document.documentElement.style.setProperty("--bo-tabs-h", bar.offsetHeight + "px");
		if (window.ResizeObserver) new ResizeObserver(sync_h).observe(bar);
		sync_h();
		bar.appendChild(nav);
		mark_tab();
	}

	// T-3116 D1: the tab shows what is on the screen: the shell's active window, the home screen when there is none
	function mark_tab() {
		const open = (beeone.shell.windows.wins || {}).active;
		const key = open ? String(open).split("/")[0] : "home";
		document.querySelectorAll(".fop-tabs [data-tab]").forEach((b) => b.classList.toggle("is-on", b.dataset.tab === (TABS.some((t) => t[0] === key) ? key : "")));
	}

	// T-3116 D1: a tap on a tab (or a button of the home screen) always shows the page: a minimized window is restored by the
	// shell (focus), a window under others comes up; set_route alone does nothing when the route is the same as the current
	function show_route(route, options) {
		const W = beeone.shell.windows;
		const key = route.join("/");
		const win = W.wins && W.wins.map && W.wins.map.get(key);
		const wrap = frappe.pages && frappe.pages[key];
		if (options) frappe.route_options = options;
		if (win && (win.state === "minimized" || W.wins.active !== key)) {
			W.focus(key);
			// the page is already built: a route option (the dialog «Додати дохід») is taken by the page itself
			if (options && wrap && wrap.fop_apply) setTimeout(() => wrap.fop_apply(), 50);
		} else if (win && options && wrap && wrap.fop_apply) wrap.fop_apply();
		else if (!win) frappe.set_route(...route);
		setTimeout(mark_tab, 0);
	}

	// T-3116 D2: on a phone the menu «Ще» is the list of the sections; in the simple mode an item opens its page at once
	// (no second level with the search and the key hints) and the menu closes
	const SECTION_ROUTE = { "fop-income": ["fop-income"], "fop-invoices": ["fop-invoice"], "fop-taxes": ["fop-taxes"], "fop-reports": ["fop-reports"], settings: ["fop-settings"] };
	function on_section(e) {
		if (!document.body.classList.contains("bo-compact")) return;
		const b = e.target.closest && e.target.closest("#bo-panel .bo-fp-sec");
		if (!b) return;
		const id = b.dataset.section;
		const route = SECTION_ROUTE[id];
		if (!route && id !== "dashboard") return;
		e.preventDefault();
		e.stopImmediatePropagation();
		if (beeone.shell.close_panel) beeone.shell.close_panel();
		if (route) show_route(route);
		else beeone.shell.windows.show_desktop({ only: true });
	}

	// T-3116 D3: the search button of the page head (the general search of the whole system) is hidden in the simple mode by
	// the css; the row of the head of a window, where nothing else is left, does not take the place on a phone
	let heads_queued = false;
	function tidy_heads() {
		if (heads_queued) return;
		heads_queued = true;
		requestAnimationFrame(() => {
			heads_queued = false;
			document.querySelectorAll(".bo-win .page-head").forEach((head) => {
				const live = [...head.querySelectorAll(".page-actions button, .page-actions .btn, .page-actions select, .page-actions input, .page-actions a")]
					.some((el) => el.id !== "small-search-button" && el.getClientRects().length);
				head.classList.toggle("fop-head-empty", !live);
			});
		});
	}

	// the mode keeps an invoice and an act on the simple page: their accounting form and list (from the menu, a link, «+»)
	// open the page fop-invoice instead — the invoice/act shown there, a new one, or «Мої рахунки/акти»
	const SIMPLE = { "service-act": "act", "sales-invoice-for-payment": "invoice" };
	function hook_router() {
		const router = frappe.router;
		if (!router || router.fop_simple) return;
		router.fop_simple = true;
		const route = router.route.bind(router);
		// before the router renders the form or the list of an act/invoice: the page of the mode instead
		router.route = function () {
			const parts = String(router.get_sub_path() || "").split("?")[0].split("/").filter(Boolean);
			const kind = SIMPLE[parts[0]];
			if (!kind) return route();
			const name = parts[1] && parts[1] !== "new" && !parts[1].startsWith("new-") && parts[1] !== "view" ? decodeURIComponent(parts[1]) : null;
			frappe.route_options = name ? { [kind === "act" ? "act" : "name"]: name } : { kind, list: parts.length === 1 || parts[1] === "view" ? 1 : 0 };
			frappe.set_route("fop-invoice");
		};
	}

	function on_click(e) {
		if (e.target.closest("[data-fop-demo]")) { const cta = document.querySelector("#bo-demo .bo-demo-cta"); if (cta) cta.click(); return; }
		const c = e.target.closest("[data-fop-ics]");
		if (c) {
			e.preventDefault();
			e.stopPropagation();
			return ics(...JSON.parse(c.dataset.fopIcs));
		}
		const t = e.target.closest("[data-fop-go]");
		if (!t || !t.closest("#fop-home, .fop-tabs")) return;
		e.preventDefault();
		e.stopPropagation();
		const target = JSON.parse(t.dataset.fopGo);
		if (Array.isArray(target)) return show_route(target);
		show_route(target.route, target.options);
	}

	// a site of a sole proprietor before the first setup: a welcome instead of the empty desktop of the big accounting,
	// the wording of the first-run dialog of the core for a sole proprietor; the setup opens on the whole screen
	const WORDS = {
		"Вітаємо": "Вітаємо в BeeOne для ФОП",
		"Як ви хочете почати?": "З чого почнемо?",
		"Заповнити демонстраційними даними": "Подивитись на прикладі",
		"Ознайомтеся з готовими зразками записів": "Демо-ФОП з доходами, податками й декларацією — можна все натискати",
		"Введіть початкові налаштування організації": "Почати свій облік",
		"Короткий майстер збирає те, що потрібно для початку справжньої роботи": "ПІБ, РНОКПП і група — це займе хвилину",
		"Початкові налаштування": "Ваш ФОП",
	};
	function reword(root) {
		const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
		for (let n = walker.nextNode(); n; n = walker.nextNode()) {
			const t = n.nodeValue.trim();
			if (WORDS[t]) n.nodeValue = n.nodeValue.replace(t, WORDS[t]);
		}
	}

	function welcome() {
		const host = document.getElementById("bo-desk-bg");
		if (!host || host.querySelector("#fop-home")) return;
		const el = document.createElement("div");
		el.id = "fop-home";
		el.innerHTML = `<div class="fop-home-in fop-welcome"><div class="fop-card fop-welcome-card">
			<span class="fop-welcome-mark">${icon("sparkle")}</span>
			<h1>Вітаємо в BeeOne для ФОП</h1>
			<p>Одна хвилина — і BeeOne сам вестиме книгу доходів, рахуватиме податки й готуватиме декларацію.</p>
			<ul><li>${icon("check")} Книга доходів — з банку або вручну</li><li>${icon("check")} ЄП, ЄСВ і ВЗ: суми, строки й квитанції з QR</li>
				<li>${icon("check")} Рахунки й акти клієнтам за хвилину</li><li>${icon("check")} Декларація заповнюється сама</li></ul>
			<button class="fop-btn fop-btn--primary fop-btn--lg" data-fop-setup="1">${icon("arrow")}<span>Налаштувати мій ФОП</span></button>
			<small class="fop-muted">Потрібні лише ПІБ, РНОКПП і група єдиного податку</small></div></div>`;
		host.prepend(el);
		el.querySelector("[data-fop-setup]").addEventListener("click", () => frappe.set_route("beeone-setup"));
	}

	function start_setup() {
		document.body.classList.add("bo-fop-desk", "bo-fop-setup");
		const observer = new MutationObserver((records) => {
			welcome();
			records.forEach((r) => r.addedNodes.forEach((n) => {
				if (n.nodeType !== 1) return;
				reword(n);
				if (n.classList.contains("bo-win") && n.dataset.key === "beeone-setup") {
					const W = beeone.shell.windows;
					const win = W.wins && W.wins.map.get("beeone-setup");
					if (win && win.state === "normal") W.toggle_max("beeone-setup");
				}
			}));
		});
		observer.observe(document.body, { childList: true, subtree: true });
		welcome();
		reword(document.body);
	}

	function start() {
		if (window.frappe && frappe.boot && frappe.boot.beeone_fop_setup) return start_setup();
		if (!active()) return;
		document.body.classList.add("bo-fop-desk");
		document.addEventListener("click", on_click, true);
		document.addEventListener("click", on_section, true);
		// the shell paints its task bar on every change of the windows (minimize, restore, open): the tab follows
		const bar = beeone.shell.taskbar;
		if (bar && bar.render && !bar.fop_wrapped) {
			const render = bar.render;
			bar.fop_wrapped = true;
			bar.render = function () {
				const out = render.apply(this, arguments);
				mark_tab();
				return out;
			};
		}
		let was_hidden = true;
		new MutationObserver((records) => {
			records.forEach((r) =>
				r.addedNodes.forEach((n) => {
					if (n.nodeType === 1 && n.classList.contains("bo-win")) maximize(n);
				})
			);
			const host = document.getElementById("bo-desk-bg");
			if (!host) return;
			mount();
			tabs();
			tidy_heads();
			// back on the desktop: fresh figures (an invoice or a payment may have been made meanwhile)
			if (was_hidden && !host.hidden) {
				const el = host.querySelector("#fop-home");
				if (el && last) refresh(el);
			}
			if (was_hidden !== host.hidden) mark_tab();
			was_hidden = host.hidden;
		}).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"] });
		mount();
		tabs();
		hook_router();
		frappe.router && frappe.router.on("change", () => setTimeout(mark_tab, 50));
	}

	if (document.body) start();
	else document.addEventListener("DOMContentLoaded", start);
})();
