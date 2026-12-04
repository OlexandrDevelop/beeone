// UI-003 / UI-008 / UI-014: обхід усього інтерфейсу HiveFirm за меню оболонки.
// Для кожної команди меню (список, звіт, сторінка, налаштування) і для форми нового документа кожного списку:
// відкриває сторінку, чекає, збирає помилки JS і консолі, невдалі запити до сервера, зависання (long tasks)
// і англійські слова інтерфейсу. Результат: report.json + report.md і скриншоти проблемних сторінок у OUT.
//
// Запуск: dev/e2e/run.sh (див. там змінні оточення).
const fs = require("fs");
const path = require("path");
const { chromium } = require(process.env.PW_CORE || "playwright-core");

const BASE = process.env.E2E_URL.replace(/\/$/, "");
const USER = process.env.E2E_USER;
const PASS = process.env.E2E_PASSWORD;
const OUT = process.env.OUT || "/tmp/hf-e2e";
const ONLY = (process.env.ONLY || "").split(",").filter(Boolean); // id розділів
const SETTLE = +(process.env.SETTLE_MS || 2500);
const FREEZE_MS = +(process.env.FREEZE_MS || 3000); // сумарні long tasks на сторінку, що вважаються зависанням

// латинські слова, які не є перекладом інтерфейсу: абревіатури, бренди, одиниці, формати
const ALLOWED = new Set(
	("ID IBAN VIN PDF XML CSV XLSX HTML JSON URL API SQL UUID GUID QR SWIFT MFO МФО ПДВ OK Ok KB MB GB " +
		"HiveFirm BeeOne Frappe Google Telegram Viber WhatsApp Excel CRM KPI FIFO LIFO USD EUR UAH PLN GBP " +
		"e-mail E-mail email Email www http https Ctrl Shift Alt Enter Esc Tab").split(" ")
);

const IGNORE_CONSOLE = [/^Traceback/, /Failed to load resource/, /favicon/i, /socket\.io/i, /WebSocket/i, /ResizeObserver loop/i, /Download the Vue Devtools/i];

function routeOf(cmd) {
	const t = cmd.target;
	switch (cmd.type) {
		case "doctype": return ["List", t];
		case "tree": return ["Tree", t];
		case "single": return ["Form", t, t];
		case "report": return ["query-report", t];
		case "route": return String(t).split("/");
		case "new": return ["Form", t, "new"];
		default: return [t];
	}
}

async function login(page) {
	await page.goto(BASE + "/login", { waitUntil: "load" });
	const res = await page.request.post(BASE + "/api/method/login", { form: { usr: USER, pwd: PASS } });
	if (!res.ok()) throw new Error("login failed: " + res.status());
	await page.goto(BASE + "/app", { waitUntil: "load" });
	await page.waitForFunction(() => window.beeone && beeone.shell && beeone.shell.sections && beeone.shell.sections.length, null, { timeout: 60000 });
}

async function englishWords(page) {
	return page.evaluate((allowed) => {
		const root = document.querySelector(".bo-win.is-active") || document.body;
		const skip = "input,textarea,select,script,style,code,pre,.list-row-container,.result,.dt-scrollable,.grid-body,.static-area,.control-value,.like-disabled-input,.ql-editor,.frappe-control[data-fieldtype='Code'],.ace_editor,.bo-taskbar,.indicator-pill .ellipsis,.tooltip-content";
		const found = new Map();
		const add = (text, where) => {
			const words = (text || "").match(/[A-Za-z][A-Za-z'-]{2,}/g) || [];
			const bad = words.filter((w) => !allowed.includes(w) && !/^[A-Z]{2,}\d*$/.test(w));
			if (bad.length) {
				const key = text.trim().slice(0, 120);
				if (!found.has(key)) found.set(key, where);
			}
		};
		const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
		for (let n = walker.nextNode(); n; n = walker.nextNode()) {
			const el = n.parentElement;
			if (!el || el.closest(skip) || !el.offsetParent) continue;
			add(n.textContent, el.tagName.toLowerCase() + (el.className && typeof el.className === "string" ? "." + el.className.split(" ")[0] : ""));
		}
		root.querySelectorAll("[placeholder]").forEach((el) => { if (el.offsetParent) add(el.getAttribute("placeholder"), "placeholder"); });
		return [...found.entries()].map(([text, where]) => ({ text, where }));
	}, [...ALLOWED]);
}

async function closeWindows(page) {
	await page.evaluate(() => {
		document.querySelectorAll(".bo-win [data-act='close']").forEach((b) => b.click());
	}).catch(() => {});
	await page.waitForTimeout(300);
	// діалог «Зберегти зміни?» для нових форм: «Ні»
	await page.evaluate(() => {
		document.querySelectorAll(".modal.show .btn").forEach((b) => { if (/^(Ні|No)$/.test(b.textContent.trim())) b.click(); });
	}).catch(() => {});
}

(async () => {
	fs.mkdirSync(path.join(OUT, "shots"), { recursive: true });
	const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
	const ctx = await browser.newContext({ viewport: { width: 1600, height: 960 }, locale: "uk-UA" });
	const page = await ctx.newPage();
	let events = [];
	page.on("pageerror", (e) => events.push({ kind: "js", text: e.message.slice(0, 400) }));
	page.on("console", (m) => {
		if (m.type() !== "error") return;
		const t = m.text();
		if (!IGNORE_CONSOLE.some((r) => r.test(t))) events.push({ kind: "console", text: t.slice(0, 400) });
	});
	page.on("response", async (r) => {
		const u = r.url();
		if (r.status() < 400 || !u.startsWith(BASE) || /socket\.io|favicon/.test(u)) return;
		const ev = { kind: "http", text: `${r.status()} ${u.replace(BASE, "").slice(0, 160)}` };
		events.push(ev);
		try {
			const body = await r.json();
			const exc = body.exception || (body.exc && JSON.parse(body.exc)[0]) || body._server_messages || "";
			ev.text += " — " + String(exc).split("\n").filter(Boolean).slice(-1)[0].slice(0, 300);
		} catch (e) {}
	});

	await login(page);
	await page.evaluate(() => {
		window.__lt = 0;
		new PerformanceObserver((l) => l.getEntries().forEach((e) => (window.__lt += e.duration))).observe({ entryTypes: ["longtask"] });
	});
	const sections = await page.evaluate(() => beeone.shell.sections.map((s) => ({ id: s.id, label: s.label, commands: s.commands })));

	const pages = [];
	for (const s of sections) {
		if (ONLY.length && !ONLY.includes(s.id)) continue;
		for (const c of s.commands) {
			pages.push({ section: s.label, label: c.label, route: routeOf(c) });
			if (c.type === "doctype") pages.push({ section: s.label, label: c.label + " — нова форма", route: ["Form", c.target, "new"] });
		}
	}

	const results = [];
	let i = 0;
	for (const p of pages) {
		i++;
		events = [];
		await page.evaluate(() => (window.__lt = 0)).catch(() => {});
		const t0 = Date.now();
		let opened = true;
		try {
			await Promise.race([
				page.evaluate((r) => { frappe.set_route(...r); }, p.route),
				new Promise((_, rej) => setTimeout(() => rej(new Error("set_route timeout")), 20000)),
			]);
			await page.waitForTimeout(SETTLE);
		} catch (e) {
			opened = false;
			events.push({ kind: "freeze", text: e.message });
		}
		let longtasks = 0, english = [], title = "";
		try {
			longtasks = Math.round(await Promise.race([
				page.evaluate(() => window.__lt),
				new Promise((_, rej) => setTimeout(() => rej(new Error("page does not respond")), 15000)),
			]));
			english = await englishWords(page);
			title = await page.evaluate(() => (document.querySelector(".bo-win.is-active .bo-win-title, .bo-win.is-active .title-text") || {}).textContent || "");
		} catch (e) {
			events.push({ kind: "freeze", text: e.message });
		}
		if (longtasks > FREEZE_MS) events.push({ kind: "slow", text: `long tasks ${longtasks} ms` });
		const r = { ...p, ms: Date.now() - t0, longtasks, title: title.trim(), events, english };
		const bad = events.length || english.length;
		if (bad) {
			r.shot = `shots/${String(i).padStart(3, "0")}.png`;
			await page.screenshot({ path: path.join(OUT, r.shot) }).catch(() => {});
		}
		results.push(r);
		console.log(`${i}/${pages.length} ${bad ? "✗" : "✓"} ${p.section} › ${p.label}` +
			(events.length ? ` | ${events.map((e) => e.kind).join(",")}` : "") + (english.length ? ` | EN ${english.length}` : ""));
		if (events.some((e) => e.kind === "freeze")) {
			// сторінка зависла: новий контекст, щоб продовжити обхід
			await page.reload({ waitUntil: "load" }).catch(() => {});
		}
		if (i % 8 === 0) await closeWindows(page);
	}
	await closeWindows(page);
	await browser.close();

	fs.writeFileSync(path.join(OUT, "report.json"), JSON.stringify(results, null, 1));
	const failed = results.filter((r) => r.events.length || r.english.length);
	const lines = [`# Обхід інтерфейсу HiveFirm`, ``, `Сторінок: ${results.length}, з проблемами: ${failed.length}`, ``];
	for (const r of failed) {
		lines.push(`## ${r.section} › ${r.label}`, `Маршрут: \`${r.route.join("/")}\`${r.shot ? ` · скриншот: ${r.shot}` : ""}`);
		for (const e of r.events) lines.push(`- **${e.kind}**: ${e.text}`);
		for (const e of r.english.slice(0, 15)) lines.push(`- EN (${e.where}): ${e.text}`);
		lines.push("");
	}
	fs.writeFileSync(path.join(OUT, "report.md"), lines.join("\n"));
	console.log(`done: ${results.length} pages, ${failed.length} with problems → ${OUT}/report.md`);
	process.exit(failed.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
