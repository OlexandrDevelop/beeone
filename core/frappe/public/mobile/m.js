/* Mobile interface /m (T-2791): the shell. The screens are the blocks the apps return (kpi, kpis, chart, list, note,
   locked, switch, approvals); this file knows no business. Vanilla JS, no build step. */
(function () {
	"use strict";
	const API = "/api/method/frappe.beeone.mobile.api.";
	const I18N = {
		uk: { today: "Сьогодні", money: "Гроші", sales: "Продажі", approvals: "Погодження", more: "Ще", refresh: "Потягніть, щоб оновити",
			loading: "Оновлюю…", offline: "Немає мережі. Дані на", updated: "Оновлено", empty: "Немає даних", error: "Не вдалося завантажити",
			retry: "Повторити", open: "Відкрити в BeeOne", approve: "Погодити", reject: "Відхилити", comment: "Коментар", reason: "Причина відхилення",
			required: "Вкажіть причину відхилення", done: "Готово", cancel: "Скасувати", devices: "Пристрої", revoke: "Відкликати", current: "цей пристрій",
			notifications: "Сповіщення", enable_push: "Увімкнути сповіщення на цьому пристрої", push_on: "Сповіщення увімкнено", push_denied: "Сповіщення заборонено в налаштуваннях пристрою",
			push_demo: "У демо-версії сповіщення не надсилаються", push_unsupported: "Цей браузер не підтримує сповіщення (на iPhone встановіть застосунок на головний екран)",
			pin: "PIN-код", pin_set: "Задати PIN-код", pin_off: "Вимкнути PIN-код", pin_enter: "Введіть PIN-код", pin_new: "Придумайте PIN із 4 цифр", pin_wrong: "Невірний PIN",
			theme: "Тема", auto: "Авто", light: "Світла", dark: "Темна", install: "Встановити застосунок", ios_hint: "Щоб встановити: «Поділитись» → «На початковий екран»",
			desktop: "Повний робочий стіл", account: "Обліковий запис", demo: "Демо-версія: дані навчальні", screens: "Розділи", swipe: "Свайп праворуч — погодити, ліворуч — відхилити",
			stale: "Дані застарілі", sign_out: "Вийти", last_seen: "остання активність" },
		en: { today: "Today", money: "Money", sales: "Sales", approvals: "Approvals", more: "More", refresh: "Pull to refresh", loading: "Refreshing…",
			offline: "No network. Data of", updated: "Updated", empty: "No data", error: "Could not load", retry: "Retry", open: "Open in BeeOne",
			approve: "Approve", reject: "Reject", comment: "Comment", reason: "Rejection reason", required: "Enter the rejection reason", done: "Done",
			cancel: "Cancel", devices: "Devices", revoke: "Revoke", current: "this device", notifications: "Notifications",
			enable_push: "Enable notifications on this device", push_on: "Notifications are on", push_denied: "Notifications are blocked in the device settings",
			push_demo: "Notifications are not sent in the demo", push_unsupported: "This browser has no notifications (on iPhone install the app first)",
			pin: "PIN code", pin_set: "Set a PIN code", pin_off: "Turn the PIN code off", pin_enter: "Enter the PIN code", pin_new: "Choose a 4-digit PIN", pin_wrong: "Wrong PIN",
			theme: "Theme", auto: "Auto", light: "Light", dark: "Dark", install: "Install the app", ios_hint: "To install: Share → Add to Home Screen",
			desktop: "Full desktop", account: "Account", demo: "Demo version: sample data", screens: "Sections", swipe: "Swipe right to approve, left to reject",
			stale: "Data is stale", sign_out: "Sign out", last_seen: "last seen" },
	};
	const lang = (document.documentElement.lang || "uk").slice(0, 2) === "uk" ? "uk" : "en";
	const T = (k) => (I18N[lang][k] || k);
	const TABS = ["today", "money", "sales", "approvals", "more"];
	const ICONS = {
		today: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
		money: '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/>',
		sales: '<path d="M4 19V9M10 19V5M16 19v-7M22 19H2"/>',
		approvals: '<path d="M5 12l4 4 10-10"/>',
		more: '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
	};
	const app = document.getElementById("app");
	const state = { boot: null, tab: "today", params: {}, data: {}, deferredInstall: null, loading: false };
	const el = (tag, cls, html) => { const n = document.createElement(tag); if (cls) n.className = cls; if (html != null) n.innerHTML = html; return n; };
	const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
	const nf = new Intl.NumberFormat(lang === "uk" ? "uk-UA" : "en-US", { maximumFractionDigits: 2, minimumFractionDigits: 0 });
	const money = (v, c) => nf.format(v || 0) + (c ? " " + c : "");
	const store = { get: (k) => { try { return localStorage.getItem("beeone_m_" + k); } catch (e) { return null; } },
		set: (k, v) => { try { v == null ? localStorage.removeItem("beeone_m_" + k) : localStorage.setItem("beeone_m_" + k, v); } catch (e) { /* private mode */ } } };

	// ------------------------------------------------------------------ API
	async function call(method, args, post) {
		const opts = { headers: { "Accept": "application/json", "X-Frappe-CSRF-Token": window.frappe_csrf_token } };
		let url = API + method;
		if (post) {
			opts.method = "POST"; opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(args || {});
		} else if (args) {
			url += "?" + new URLSearchParams(Object.fromEntries(Object.entries(args).map(([k, v]) => [k, typeof v === "object" ? JSON.stringify(v) : v])));
		}
		return request(url, opts);
	}
	async function callMethod(method, args) {
		return request("/api/method/" + method, { method: "POST", headers: { "Accept": "application/json", "Content-Type": "application/json",
			"X-Frappe-CSRF-Token": window.frappe_csrf_token }, body: JSON.stringify(args || {}) });
	}
	async function request(url, opts) {
		const r = await fetch(url, opts);
		if (r.status === 401 || r.status === 403 && !r.headers.get("content-type")) { location.href = "/login?redirect-to=/m"; throw new Error("auth"); }
		const body = await r.json().catch(() => ({}));
		if (!r.ok) {
			let msg = body.exception || "";
			try { const m = JSON.parse(body._server_messages || "[]"); if (m.length) msg = JSON.parse(m[0]).message; } catch (e) { /* plain */ }
			const err = new Error(msg.replace(/^[\w.]+: /, "") || T("error")); err.status = r.status; err.offline = body.offline; throw err;
		}
		return body;
	}

	// ------------------------------------------------------------------ blocks
	function kpi(b) {
		const value = b.text != null ? esc(b.text) : money(b.value) + (b.currency ? "<small>" + esc(b.currency) + "</small>" : "");
		return el("div", "m-kpi " + (b.size || "") + (b.tone ? " t-" + b.tone : ""), `<div class="l">${esc(b.label)}</div><div class="v">${value}</div>` + (b.hint ? `<div class="h">${esc(b.hint)}</div>` : ""));
	}
	function chart(b) {
		const card = el("div", "m-card m-chart", b.title ? `<h2>${esc(b.title)}</h2>` : "");
		const values = (b.series && b.series[0] && b.series[0].values) || [];
		if (!values.length) { card.appendChild(el("div", "m-empty", T("empty"))); return card; }
		const W = 320, H = 140, pad = 16, n = values.length;
		const max = Math.max(0, ...values), min = Math.min(0, ...values), span = (max - min) || 1;
		const y = (v) => pad + (H - 2 * pad - 12) * (1 - (v - min) / span), x = (i) => pad + (W - 2 * pad) * (n === 1 ? .5 : i / (n - 1));
		let g = "";
		if (b.kind === "line") {
			g += `<polyline class="ln" points="${values.map((v, i) => x(i).toFixed(1) + "," + y(v).toFixed(1)).join(" ")}"/>`;
			if (min < 0) g += `<line class="zero" x1="${pad}" x2="${W - pad}" y1="${y(0)}" y2="${y(0)}"/>`;
		} else {
			const bw = Math.max(2, (W - 2 * pad) / n * .62);
			g += values.map((v, i) => { const cx = pad + (W - 2 * pad) * (i + .5) / n, y0 = y(0), y1 = y(v);
				return `<rect class="bar ${v < 0 ? "neg" : ""}" x="${(cx - bw / 2).toFixed(1)}" y="${Math.min(y0, y1).toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1, Math.abs(y0 - y1)).toFixed(1)}" rx="2"/>`; }).join("");
		}
		const labels = b.labels || [];
		g += `<text class="ax" x="${pad}" y="${H - 2}">${esc(labels[0] || "")}</text><text class="ax" text-anchor="end" x="${W - pad}" y="${H - 2}">${esc(labels[labels.length - 1] || "")}</text>`;
		card.insertAdjacentHTML("beforeend", `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(b.title || "")}">${g}</svg>`);
		if (b.footer) card.appendChild(el("div", "m-note", esc(b.footer)));
		return card;
	}
	function list(b) {
		const card = el("div", "m-card", b.title ? `<h2>${esc(b.title)}</h2>` : "");
		if (!b.items || !b.items.length) { card.appendChild(el("div", "m-empty", esc(b.empty || T("empty")))); return card; }
		const ul = el("ul", "m-list");
		b.items.forEach((it, i) => {
			const li = el("li", "", `<div class="a"><div class="t">${esc(it.title)}</div>${it.subtitle ? `<div class="s">${esc(it.subtitle)}</div>` : ""}</div>` +
				`<div class="r ${it.tone ? "t-" + it.tone : ""}" ${it.tone ? `style="color:var(--${it.tone})"` : ""}>${it.text != null ? esc(it.text) : money(it.value, it.currency)}</div>`);
			if (it.detail || it.href) { li.dataset.i = i; li.addEventListener("click", () => itemSheet(it)); }
			ul.appendChild(li);
		});
		card.appendChild(ul);
		return card;
	}
	function itemSheet(it) {
		const s = sheet(it.title);
		(it.detail || []).forEach(([l, v]) => s.body.appendChild(el("div", "row", `<span>${esc(l)}</span><span>${esc(v)}</span>`)));
		if (it.href) s.body.appendChild(el("a", "m-btn ghost", T("open"))).href = it.href;
	}
	function switcher(b) {
		const box = el("div", "m-switch");
		b.options.forEach(([v, l]) => { const btn = el("button", v === b.value ? "on" : "", esc(l)); btn.addEventListener("click", () => { state.params[state.current] = { ...(state.params[state.current] || {}), [b.param]: v }; load(true); }); box.appendChild(btn); });
		return box;
	}
	function approvals(b) {
		const wrap = el("div");
		if (!b.items.length) { wrap.appendChild(el("div", "m-card m-empty", esc(b.empty || T("empty")))); return wrap; }
		if (b.can_decide) wrap.appendChild(el("div", "m-note", T("swipe")));
		b.items.forEach((it) => wrap.appendChild(approvalCard(b, it)));
		return wrap;
	}
	function approvalCard(b, it) {
		const row = el("div", "m-swipe", `<div class="bgl">${T("approve")}</div><div class="bgr">${T("reject")}</div>`);
		const card = el("div", "m-card", `<div class="s" style="color:var(--ink-3);font-size:13px">${esc(it.number || "")} · ${esc(it.date || "")}</div><div class="t" style="font-weight:600">${esc(it.title)}</div>` +
			`<div class="amount">${money(it.amount, it.currency)}</div>${it.subtitle ? `<div class="s" style="color:var(--ink-2);font-size:14px">${esc(it.subtitle)}</div>` : ""}`);
		row.appendChild(card);
		let x0 = null, dx = 0;
		card.addEventListener("pointerdown", (e) => { if (!b.can_decide) return; x0 = e.clientX; dx = 0; row.classList.add("drag"); card.style.transition = "none"; card.setPointerCapture(e.pointerId); });
		card.addEventListener("pointermove", (e) => { if (x0 == null) return; dx = e.clientX - x0; card.style.transform = `translateX(${dx}px)`; });
		const end = () => { if (x0 == null) return; x0 = null; row.classList.remove("drag"); card.style.transition = ""; card.style.transform = "";
			if (dx > 90) decide(b, it, "approve"); else if (dx < -90) decide(b, it, "reject"); else if (Math.abs(dx) < 6) itemSheet({ title: it.title, detail: it.detail, href: it.href }); dx = 0; };
		card.addEventListener("pointerup", end); card.addEventListener("pointercancel", end);
		return row;
	}
	function decide(b, it, how) {
		const s = sheet(T(how) + " · " + money(it.amount, it.currency));
		s.body.appendChild(el("div", "s", esc(it.title)));
		const box = el("textarea"); box.rows = 3; box.placeholder = how === "reject" ? T("reason") : T("comment");
		s.body.appendChild(box);
		const err = el("div", "m-note bad"); s.body.appendChild(err);
		const go = el("button", "m-btn " + (how === "reject" ? "bad" : "ok"), T(how)); s.body.appendChild(go);
		go.addEventListener("click", async () => {
			if (how === "reject" && !box.value.trim()) { err.textContent = T("required"); return; }
			go.disabled = true;
			try { await callMethod(b[how], { name: it.name, comment: box.value.trim() }); s.close(); load(true); } catch (e) { err.textContent = e.message; go.disabled = false; }
		});
	}
	const BLOCKS = { kpi, kpis: (b) => { const g = el("div", "m-kpis"); b.items.forEach((i) => g.appendChild(kpi({ size: "m", ...i }))); return g; }, chart, list, switch: switcher, approvals,
		note: (b) => el("div", "m-note " + (b.tone || ""), esc(b.text)), locked: (b) => el("div", "m-card m-empty", "🔒 " + esc(b.text)) };

	// ------------------------------------------------------------------ sheets
	function sheet(title) {
		const bg = el("div", "m-sheet-bg"), box = el("div", "m-sheet", `<div class="grip"></div><h3>${esc(title)}</h3>`);
		const body = el("div"); box.appendChild(body);
		document.body.append(bg, box);
		requestAnimationFrame(() => { bg.classList.add("on"); box.classList.add("on"); });
		const close = () => { bg.style.pointerEvents = "none"; box.style.pointerEvents = "none"; bg.classList.remove("on"); box.classList.remove("on"); setTimeout(() => { bg.remove(); box.remove(); }, 260); };
		bg.addEventListener("click", close);
		let y0 = null; box.addEventListener("touchstart", (e) => { if (box.scrollTop <= 0) y0 = e.touches[0].clientY; });
		box.addEventListener("touchend", (e) => { if (y0 != null && e.changedTouches[0].clientY - y0 > 90) close(); y0 = null; });
		return { body, close };
	}

	// ------------------------------------------------------------------ views
	function screenFor(tab) { return state.boot.screens.find((s) => s.tab === tab); }
	function render() {
		const boot = state.boot;
		app.innerHTML = "";
		const head = el("div", "m-head", `<h1>${esc(T(state.tab))}</h1><small id="m-stamp"></small>`);
		const main = el("div", "m-main"); const ptr = el("div", "m-ptr", T("refresh"));
		const view = el("div", "m-view"); main.append(ptr, view);
		app.append(head);
		if (boot.demo) app.appendChild(el("div", "m-banner", T("demo")));
		const banner = el("div"); banner.id = "m-banner"; app.append(banner, main);
		const tabs = el("nav", "m-tabs");
		TABS.forEach((t) => {
			if (t !== "more" && !screenFor(t)) return;
			const b = el("button", t === state.tab ? "on" : "", `<svg viewBox="0 0 24 24">${ICONS[t]}</svg><span>${T(t)}</span>`);
			b.addEventListener("click", () => { state.tab = t; render(); load(); });
			tabs.appendChild(b);
		});
		app.appendChild(tabs);
		state.view = view; state.main = main; state.ptr = ptr;
		pullToRefresh(main, ptr);
		return view;
	}
	function paint(data) {
		state.view.innerHTML = "";
		(data.blocks || []).forEach((b) => { const f = BLOCKS[b.type]; if (f) state.view.appendChild(f(b)); });
		const stamp = document.getElementById("m-stamp"), banner = document.getElementById("m-banner");
		if (stamp) stamp.textContent = T("updated") + " " + new Date(data.offline_at || data.updated.replace(" ", "T")).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
		if (banner) { banner.innerHTML = ""; if (data.offline_at) banner.appendChild(el("div", "m-banner warn", T("offline") + " " + new Date(data.offline_at).toLocaleString(lang))); }
		const approvalsBlock = (data.blocks || []).find((b) => b.type === "approvals");
		if (approvalsBlock) state.pending = approvalsBlock.items.length;
	}
	async function load(force) {
		const tab = state.tab;
		state.current = null;
		if (tab === "more") return renderMore();
		const sc = screenFor(tab);
		if (!sc) return;
		state.current = sc.id;
		if (!force && state.data[sc.id]) paint(state.data[sc.id]);
		else { state.view.innerHTML = ""; state.view.append(el("div", "m-skeleton"), el("div", "m-skeleton")); }
		try {
			const r = await call("screen", { screen_id: sc.id, params: state.params[sc.id] || {} });
			state.data[sc.id] = r.message; if (state.tab === tab) paint(r.message);
		} catch (e) {
			if (state.tab !== tab) return;
			state.view.innerHTML = "";
			const card = el("div", "m-card m-empty", esc(e.message || T("error")));
			const retry = el("button", "m-btn ghost", T("retry")); retry.addEventListener("click", () => load(true)); card.appendChild(retry); state.view.appendChild(card);
		}
	}
	function pullToRefresh(main, ptr) {
		let y0 = null, pulled = 0;
		main.addEventListener("touchstart", (e) => { y0 = main.scrollTop <= 0 ? e.touches[0].clientY : null; pulled = 0; }, { passive: true });
		main.addEventListener("touchmove", (e) => { if (y0 == null) return; pulled = e.touches[0].clientY - y0; if (pulled > 10) { ptr.classList.add("on"); ptr.textContent = pulled > 70 ? T("loading") : T("refresh"); } }, { passive: true });
		main.addEventListener("touchend", () => { ptr.classList.remove("on"); if (y0 != null && pulled > 70) { ptr.classList.add("on"); load(true).finally(() => ptr.classList.remove("on")); } y0 = null; });
	}

	// ------------------------------------------------------------------ «Ще»
	async function renderMore() {
		const v = state.view; v.innerHTML = "";
		const more = state.boot.screens.filter((s) => s.tab === "more");
		const c1 = el("div", "m-card", `<h2>${T("screens")}</h2>`);
		more.forEach((s) => { const r = el("div", "m-switchrow", `<span>${esc(s.label)}</span><span>›</span>`); r.addEventListener("click", () => openMoreScreen(s)); c1.appendChild(r); });
		v.appendChild(c1);
		const c2 = el("div", "m-card", `<h2>${T("notifications")}</h2>`); v.appendChild(c2);
		pushCard(c2);
		const c3 = el("div", "m-card", `<h2>${T("devices")}</h2>`); v.appendChild(c3);
		devicesCard(c3);
		const c4 = el("div", "m-card", `<h2>${T("account")}</h2>`); v.appendChild(c4);
		c4.appendChild(el("div", "s", esc(state.boot.full_name || state.boot.user)));
		const th = el("div", "m-switch");
		["auto", "light", "dark"].forEach((t) => { const b = el("button", (store.get("theme") || "auto") === t ? "on" : "", T(t)); b.addEventListener("click", () => { store.set("theme", t); applyTheme(); renderMore(); }); th.appendChild(b); });
		c4.append(el("div", "s", T("theme")), th);
		const pinBtn = el("button", "m-btn ghost", store.get("pin") ? T("pin_off") : T("pin_set"));
		pinBtn.addEventListener("click", () => store.get("pin") ? (store.set("pin", null), store.set("salt", null), renderMore()) : setPin());
		c4.appendChild(pinBtn);
		if (state.deferredInstall) { const b = el("button", "m-btn", T("install")); b.addEventListener("click", () => { state.deferredInstall.prompt(); state.deferredInstall = null; b.remove(); }); c4.appendChild(b); }
		else if (isIos() && !standalone()) c4.appendChild(el("div", "m-note", T("ios_hint")));
		c4.appendChild(Object.assign(el("a", "m-btn ghost", T("desktop")), { href: "/desk" }));
		c4.appendChild(Object.assign(el("a", "m-btn ghost", T("sign_out")), { href: "/login" }));
		const signOut = c4.lastChild; signOut.addEventListener("click", (e) => { e.preventDefault(); fetch("/api/method/logout", { method: "POST", headers: { "X-Frappe-CSRF-Token": window.frappe_csrf_token } }).finally(() => { location.href = "/login"; }); });
	}
	async function openMoreScreen(s) {
		const sh = sheet(s.label);
		sh.body.appendChild(el("div", "m-skeleton"));
		try { const r = await call("screen", { screen_id: s.id, params: {} }); sh.body.innerHTML = ""; (r.message.blocks || []).forEach((b) => { const f = BLOCKS[b.type]; if (f) sh.body.appendChild(f(b)); }); }
		catch (e) { sh.body.innerHTML = esc(e.message); }
	}
	const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent);
	const standalone = () => window.matchMedia("(display-mode: standalone)").matches || navigator.standalone;
	async function pushCard(card) {
		if (state.boot.demo) return card.appendChild(el("div", "m-note", T("push_demo")));
		if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) return card.appendChild(el("div", "m-note", T("push_unsupported")));
		const reg = await navigator.serviceWorker.ready, sub = await reg.pushManager.getSubscription();
		if (!sub) {
			if (Notification.permission === "denied") return card.appendChild(el("div", "m-note warn", T("push_denied")));
			const b = el("button", "m-btn", T("enable_push")); card.appendChild(b);
			b.addEventListener("click", async () => {
				if ((await Notification.requestPermission()) !== "granted") return renderMore();
				const key = Uint8Array.from(atob(state.boot.vapid_key.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
				const s = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
				await call("register_device", { subscription: s.toJSON(), label: deviceLabel() }, true);
				renderMore();
			});
			return;
		}
		card.appendChild(el("div", "m-note ok", T("push_on")));
		const mine = (await call("devices")).message.find((d) => d.current);
		if (!mine) return;
		state.boot.events.forEach((ev) => {
			const row = el("label", "m-switchrow", `<span>${esc(ev.label)}</span>`); const cb = el("input"); cb.type = "checkbox"; cb.checked = mine.events.includes(ev.id);
			cb.addEventListener("change", async () => { const on = new Set(mine.events); cb.checked ? on.add(ev.id) : on.delete(ev.id); mine.events = [...on]; await call("set_events", { name: mine.name, events: mine.events }, true); });
			row.appendChild(cb); card.appendChild(row);
		});
	}
	const deviceLabel = () => (isIos() ? "iPhone/iPad" : /android/i.test(navigator.userAgent) ? "Android" : "Browser") + (standalone() ? " (app)" : "");
	async function devicesCard(card) {
		try {
			const rows = (await call("devices")).message;
			if (!rows.length) return card.appendChild(el("div", "m-empty", T("empty")));
			rows.forEach((d) => { const r = el("div", "m-switchrow", `<span><div>${esc(d.label)}${d.current ? " · " + T("current") : ""}</div><div class="s" style="font-size:12px;color:var(--ink-3)">${T("last_seen")} ${esc(d.last_seen.slice(0, 16))}</div></span>`);
				const b = el("button", "m-btn ghost", T("revoke")); b.style.width = "auto"; b.style.margin = "0"; b.addEventListener("click", async () => { await call("revoke_device", { name: d.name }, true); if (d.current) location.reload(); else renderMore(); }); r.appendChild(b); card.appendChild(r); });
		} catch (e) { card.appendChild(el("div", "m-empty", esc(e.message))); }
	}

	// ------------------------------------------------------------------ theme, PIN, start
	function applyTheme() { document.documentElement.dataset.theme = store.get("theme") || "auto"; }
	async function hash(pin, salt) {
		const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(pin), "PBKDF2", false, ["deriveBits"]);
		const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", salt: new TextEncoder().encode(salt), iterations: 100000, hash: "SHA-256" }, key, 256);
		return Array.from(new Uint8Array(bits)).map((b) => b.toString(16).padStart(2, "0")).join("");
	}
	function pinPad(title, onDone, cancelable) {
		const box = el("div", "m-lock", `<h3>${esc(title)}</h3><div class="dots"><i></i><i></i><i></i><i></i></div><div class="m-note bad" id="pin-err"></div>`);
		const pad = el("div", "m-pad"); let pin = "";
		const dots = () => box.querySelectorAll("i").forEach((d, i) => d.classList.toggle("on", i < pin.length));
		"123456789 0⌫".split("").forEach((k) => { const b = el("button", "", k.trim()); if (!k.trim()) b.style.visibility = "hidden";
			b.addEventListener("click", async () => { if (k === "⌫") pin = pin.slice(0, -1); else if (pin.length < 4) pin += k; dots(); if (pin.length === 4) { const ok = await onDone(pin); if (ok === false) { pin = ""; dots(); box.querySelector("#pin-err").textContent = T("pin_wrong"); } else box.remove(); } }); pad.appendChild(b); });
		box.appendChild(pad);
		if (cancelable) { const c = el("button", "m-btn ghost", T("cancel")); c.style.width = "auto"; c.addEventListener("click", () => box.remove()); box.appendChild(c); }
		document.body.appendChild(box);
	}
	function setPin() { pinPad(T("pin_new"), async (pin) => { const salt = Math.random().toString(36).slice(2); store.set("salt", salt); store.set("pin", await hash(pin, salt)); renderMore(); }, true); }
	let hiddenAt = 0;
	function lockIfNeeded() { if (store.get("pin") && !document.querySelector(".m-lock")) pinPad(T("pin_enter"), async (pin) => (await hash(pin, store.get("salt"))) === store.get("pin")); }
	document.addEventListener("visibilitychange", () => {
		if (document.hidden) { hiddenAt = Date.now(); return; }
		if (hiddenAt && Date.now() - hiddenAt > 60000) lockIfNeeded();
		if (state.boot && Date.now() - hiddenAt > 120000) load(true);
	});
	window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); state.deferredInstall = e; });

	async function start() {
		applyTheme();
		if ("serviceWorker" in navigator) navigator.serviceWorker.register("/m/sw.js", { scope: "/m" }).catch(() => 0);
		lockIfNeeded();
		try { state.boot = (await call("bootstrap")).message; }
		catch (e) { app.appendChild(el("div", "m-card m-empty", esc(e.message))); return; }
		const first = TABS.find((t) => screenFor(t)) || "more";
		state.tab = TABS.includes(location.hash.slice(1)) ? location.hash.slice(1) : first;
		render(); load();
	}
	start();
})();
