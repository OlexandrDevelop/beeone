// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// The page «Доходи» (mode «ФОП»): the receipts of the period grouped by months, the ones to answer «дохід чи ні» on top.
// The look is the one of beeone_fop_desk.css (.fop-ui); the data are beeone_app.money.fop_income.get_feed.
const FOP_INCOME_METHOD = "beeone_app.money.page.fop_income.fop_income.";

frappe.pages["fop-income"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "Доходи", single_column: true });
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const icon = (name) => (window.beeone && beeone.ui ? beeone.ui.icon(name) : "");
	const SYMBOL = { UAH: "₴", USD: "$", EUR: "€", PLN: "zł", GBP: "£" };
	const num = (v) => new Intl.NumberFormat("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v || 0);
	const money = (v, cur) => (cur && cur !== "UAH" ? `${SYMBOL[cur] || cur} ${num(v)}` : `${num(v)} ₴`);
	const MONTHS = ["Січень", "Лютий", "Березень", "Квітень", "Травень", "Червень", "Липень", "Серпень", "Вересень", "Жовтень", "Листопад", "Грудень"];
	const MONTHS_OF = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"];
	const day = (s) => new Date(String(s).slice(0, 10) + "T00:00:00");
	const ymd = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
	const ini = (name) => String(name || "?").replace(/^(ТОВ|ФОП|ПП|ПрАТ|АТ)\s*/i, "").replace(/[«»"']/g, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
	const SOURCE = { "Банк": ["landmark", "з банку"], "Вручну": ["wallet", "на рахунок"], "Каса": ["cash", "готівкою"] };

	const now = new Date();
	const q0 = new Date(now.getFullYear(), Math.floor(now.getMonth() / 3) * 3, 1);
	const PERIODS = [
		{ key: "q", label: "Цей квартал", from: q0, to: now },
		{ key: "pq", label: "Минулий квартал", from: new Date(q0.getFullYear(), q0.getMonth() - 3, 1), to: new Date(q0.getFullYear(), q0.getMonth(), 0) },
		{ key: "y", label: `${now.getFullYear()} рік`, from: new Date(now.getFullYear(), 0, 1), to: now },
		{ key: "py", label: `${now.getFullYear() - 1} рік`, from: new Date(now.getFullYear() - 1, 0, 1), to: new Date(now.getFullYear() - 1, 11, 31) },
	];
	let period = PERIODS[0];
	let view = "income"; // «Дохід» (the book) or «Усі операції» (every receipt and payment of the bank and the cash)

	const root = $('<div class="fop-ui fop-inc"></div>').appendTo($(page.body));

	function call(method, args, done) {
		frappe.call({ method: FOP_INCOME_METHOD + method, args, freeze: true, callback: (r) => done && done(r.message) });
	}

	function pick_reason(reasons, done) {
		frappe.prompt(
			[{ fieldname: "reason", fieldtype: "Select", label: "Причина", reqd: 1, options: reasons.map((r) => ({ value: r.value, label: r.label })) }],
			(values) => done(values.reason),
			"Це не дохід. Чому?",
			"Далі"
		);
	}

	function render(feed) {
		const entries = feed.rows.filter((r) => r.kind === "entry");
		const lines = feed.rows.filter((r) => r.kind === "line");
		const incomes = entries.filter((r) => r.income);
		const months = {};
		entries.forEach((r) => {
			const k = String(r.date).slice(0, 7);
			(months[k] = months[k] || { rows: [], sum: 0 }).rows.push(r);
			if (r.income) months[k].sum += r.amount || 0;
		});
		const biggest = incomes.reduce((m, r) => (r.amount > (m ? m.amount : -1) ? r : m), null);

		root.html(`
			<div class="fop-inc-top">
				${views()}
				<div class="fop-seg fop-periods">${PERIODS.map((p) => `<button type="button" data-p="${p.key}" class="${p === period ? "is-on" : ""}">${esc(p.label)}</button>`).join("")}</div>
				<button class="fop-btn" data-act="import">${icon("inbox")}<span>Імпорт із таблиці</span></button>
				<button class="fop-btn fop-btn--primary" data-act="add">${icon("plus")}<span>Додати дохід</span></button>
			</div>
			<div class="fop-inc-kpis">
				<div class="fop-card fop-inc-kpi is-main"><span>Дохід за період</span><b>${esc(money(feed.income))}</b><small>${esc(range_text(feed))}</small></div>
				<div class="fop-card fop-inc-kpi"><span>Надходжень</span><b>${incomes.length}</b><small>${entries.length - incomes.length ? `ще ${entries.length - incomes.length} не дохід` : "усі — дохід"}</small></div>
				<div class="fop-card fop-inc-kpi"><span>Найбільше</span><b>${biggest ? esc(money(biggest.amount)) : "—"}</b><small>${biggest ? esc(biggest.counterparty_name || "") : ""}</small></div>
			</div>
			${lines.length ? `<section class="fop-inc-ask"><h3>${icon("alert")} Потрібна ваша відповідь <span class="fop-chip is-warn">${lines.length}</span></h3>${lines.map(line_card).join("")}</section>` : ""}
			${Object.keys(months).length ? Object.keys(months).sort().reverse().map((k) => month_block(k, months[k])).join("")
				: `<div class="fop-card fop-inc-empty">${icon("inbox")}<b>За цей період надходжень немає</b><span>Додайте дохід вручну або підключіть банк — виписка підтягнеться сама.</span>
					<div><button class="fop-btn fop-btn--primary" data-act="add">${icon("plus")}<span>Додати дохід</span></button> <button class="fop-btn" data-act="import">${icon("inbox")}<span>Імпорт із таблиці</span></button> <button class="fop-btn" data-route="fop-bank">${icon("landmark")}<span>Підключити банк</span></button></div></div>`}`);

		const all = {};
		feed.rows.forEach((r) => (all[r.name] = r));
		bind_top();
		root.find("[data-route]").on("click", function () { frappe.set_route(this.dataset.route); });
		root.find("[data-yes]").on("click", function () { call("answer_line", { line: this.dataset.yes, answer: "yes" }, load); });
		root.find("[data-no]").on("click", function () {
			const row = all[this.dataset.no];
			pick_reason(row.reasons, (reason) => call("answer_line", { line: row.name, answer: "no", reason }, load));
		});
		root.find("[data-switch]").on("click", function (e) {
			e.stopPropagation();
			const row = all[this.dataset.switch];
			if (row.income) pick_reason(row.reasons, (reason) => call("switch", { document_type: row.document_type, document: row.document, target: "non_income", reason }, load));
			else call("switch", { document_type: row.document_type, document: row.document, target: "income" }, load);
		});
		root.find("[data-open]").on("click", function () { details(all[this.dataset.open]); });
	}

	function range_text(feed) {
		const a = day(feed.date_from), b = day(feed.date_to);
		return `${a.getDate()} ${MONTHS_OF[a.getMonth()]} — ${b.getDate()} ${MONTHS_OF[b.getMonth()]} ${b.getFullYear()}`;
	}

	function line_card(r) {
		return `<div class="fop-ask-row"><span class="fop-ava">${esc(ini(r.counterparty_name))}</span>
			<div class="fop-li-main"><b>${esc(r.counterparty_name || "Невідомий платник")}</b><small>${esc(day(r.date).getDate() + " " + MONTHS_OF[day(r.date).getMonth()])} · ${esc(r.question)}</small></div>
			<b class="fop-ask-sum">${esc(money(r.amount_currency, r.currency))}</b>
			<div class="fop-ask-btns"><button class="fop-btn fop-btn--primary" data-yes="${esc(r.name)}">Так, дохід</button><button class="fop-btn" data-no="${esc(r.name)}">Ні</button></div></div>`;
	}

	function month_block(key, m) {
		const [y, mo] = key.split("-");
		return `<section class="fop-card fop-inc-month"><header><h3>${MONTHS[+mo - 1]} ${y}</h3><b>${esc(money(m.sum))}</b></header>
			<ul class="fop-feed is-click">${m.rows.map(row).join("")}</ul></section>`;
	}

	function row(r) {
		const [ic, src] = SOURCE[r.source] || ["file", r.source];
		const foreign = r.currency && r.currency !== "UAH" && r.amount_currency != null;
		const d = day(r.date);
		const toggle = r.switchable
			? `<button class="fop-toggle ${r.income ? "is-on" : ""}" data-switch="${esc(r.name)}" title="${r.income ? "Позначити: не дохід" : "Позначити як дохід"}"><i></i><span>${r.income ? "дохід" : "не дохід"}</span></button>`
			: `<span class="fop-chip is-${r.income ? "good" : "none"}">${r.income ? "дохід" : "не дохід"}</span>`;
		return `<li data-open="${esc(r.name)}" class="${r.income ? "" : "is-off"}"><span class="fop-ava">${esc(ini(r.counterparty_name))}</span>
			<span class="fop-li-main"><b>${esc(r.counterparty_name || "Без контрагента")}</b><small>${d.getDate()} ${MONTHS_OF[d.getMonth()]} · ${icon(ic)} ${esc(src)}</small></span>
			<span class="fop-li-end"><b class="${r.income ? "is-good" : ""}">${r.income ? "+" : ""}${esc(money(r.amount))}</b><small>${foreign ? esc(money(r.amount_currency, r.currency)) : ""}</small></span>
			${toggle}</li>`;
	}

	function load() {
		if (view === "all") return call("get_operations", { date_from: ymd(period.from), date_to: ymd(period.to) }, render_all);
		call("get_feed", { date_from: ymd(period.from), date_to: ymd(period.to) }, render);
	}

	function views() {
		return `<div class="fop-seg fop-views">${[["income", "Дохід"], ["all", "Усі операції"]].map(([k, l]) => `<button type="button" data-v="${k}" class="${k === view ? "is-on" : ""}">${l}</button>`).join("")}</div>`;
	}

	function bind_top() {
		root.find("[data-p]").on("click", function () { period = PERIODS.find((p) => p.key === this.dataset.p); load(); });
		root.find("[data-v]").on("click", function () { view = this.dataset.v; load(); });
		root.find('[data-act="add"]').off("click").on("click", add_income);
		root.find('[data-act="import"]').off("click").on("click", import_dialog);
	}

	// a row of the book: what it is and what can be done, without the accounting form (it opens only on request)
	function details(r) {
		if (!r) return;
		const [ic, src] = SOURCE[r.source] || ["file", r.source];
		const foreign = r.currency && r.currency !== "UAH" && r.amount_currency != null;
		const d = new frappe.ui.Dialog({ title: r.counterparty_name || "Надходження", size: "small" });
		$(d.body).html(`<div class="fop-ui fop-detail">
			<div class="fop-detail-sum ${r.income ? "is-good" : ""}">${r.income ? "+" : ""}${esc(money(r.amount))}</div>
			${foreign ? `<div class="fop-muted">${esc(money(r.amount_currency, r.currency))} за курсом НБУ</div>` : ""}
			<dl class="fop-detail-dl"><dt>Дата</dt><dd>${esc(frappe.datetime.str_to_user(r.date))}</dd><dt>Як надійшло</dt><dd>${icon(ic)} ${esc(src)}</dd>
				<dt>У книзі доходів</dt><dd>${r.income ? '<span class="fop-chip is-good">дохід</span>' : '<span class="fop-chip">не дохід</span>'}</dd></dl>
			<div class="fop-detail-acts">${r.switchable ? `<button class="fop-btn" data-x="switch">${r.income ? "Це не дохід" : "Це дохід"}</button>` : ""}
				${r.document && r.source !== "Банк" ? '<button class="fop-link fop-danger" data-x="cancel">Скасувати запис</button>' : ""}</div></div>`);
		$(d.body).find('[data-x="switch"]').on("click", () => {
			d.hide();
			if (r.income) pick_reason(r.reasons, (reason) => call("switch", { document_type: r.document_type, document: r.document, target: "non_income", reason }, load));
			else call("switch", { document_type: r.document_type, document: r.document, target: "income" }, load);
		});
		$(d.body).find('[data-x="cancel"]').on("click", () => frappe.confirm("Скасувати цей запис? Він зникне з книги доходів і з податків.", () => {
			d.hide();
			call("cancel_income", { document_type: r.document_type, document: r.document }, () => { frappe.show_alert({ message: "Запис скасовано", indicator: "green" }); load(); });
		}));
		d.show();
	}

	// «Усі операції»: receipts (+) and payments (−) of the bank and the cash by months, as a bank app shows them
	const purpose = (p) => (String(p || "").startsWith("*;") ? String(p).split(";")[3] || p : p || "");
	const bank_of = (a) => String(a || "").split(", ").pop();
	const KIND_ICON = { tax_payment: "percent", currency_exchange: "refresh", currency_sale: "refresh", customer_payment: "coins", cash_withdrawal: "cash" };

	function render_all(data) {
		const months = {};
		data.rows.forEach((r) => {
			const k = r.date.slice(0, 7);
			(months[k] = months[k] || []).push(r);
		});
		const totals = Object.entries(data.totals);
		root.html(`
			<div class="fop-inc-top">${views()}
				<div class="fop-seg fop-periods">${PERIODS.map((p) => `<button type="button" data-p="${p.key}" class="${p === period ? "is-on" : ""}">${esc(p.label)}</button>`).join("")}</div>
				<button class="fop-btn" data-act="import">${icon("inbox")}<span>Імпорт із таблиці</span></button>
				<button class="fop-btn fop-btn--primary" data-act="add">${icon("plus")}<span>Додати дохід</span></button>
			</div>
			<div class="fop-inc-kpis is-ops">${totals.length ? totals.map(([cur, t]) => `
				<div class="fop-card fop-inc-kpi fop-ops-kpi"><span>${esc(cur === "UAH" ? "Гривня" : cur)}</span>
					<div><small>надійшло</small><b class="is-good">+${esc(money(t.in, cur))}</b></div>
					${t.out ? `<div><small>витрачено</small><b>−${esc(money(t.out, cur))}</b></div>` : ""}</div>`).join("")
				: '<div class="fop-card fop-inc-kpi"><span>Операцій за період немає</span><b>—</b></div>'}</div>
			${Object.keys(months).sort().reverse().map((k) => {
				const [y, mo] = k.split("-");
				return `<section class="fop-card fop-inc-month"><header><h3>${MONTHS[+mo - 1]} ${y}</h3><small class="fop-muted">${months[k].length} операц.</small></header>
				<ul class="fop-feed is-click">${months[k].map((r, i) => op_row(r, `${k}:${i}`)).join("")}</ul></section>`;
			}).join("")}`);
		const all = {};
		Object.keys(months).forEach((k) => months[k].forEach((r, i) => (all[`${k}:${i}`] = r)));
		bind_top();
		root.find("[data-op]").on("click", function () { op_details(all[this.dataset.op]); });
	}

	function op_details(r) {
		const d = new frappe.ui.Dialog({ title: r.counterparty_name || r.kind_label || "Операція", size: "small" });
		$(d.body).html(`<div class="fop-ui fop-detail">
			<div class="fop-detail-sum ${r.sign > 0 ? "is-good" : ""}">${r.sign > 0 ? "+" : "−"}${esc(money(r.amount, r.currency))}</div>
			<dl class="fop-detail-dl"><dt>Дата</dt><dd>${esc(frappe.datetime.str_to_user(r.date))}</dd><dt>Операція</dt><dd>${esc(r.kind_label)}</dd>
				<dt>${r.bank ? "Рахунок" : "Каса"}</dt><dd>${esc(r.bank ? r.account_name : "Готівка")}</dd>
				${purpose(r.purpose) ? `<dt>Призначення</dt><dd>${esc(purpose(r.purpose))}</dd>` : ""}</dl>
</div>`);
		d.show();
	}

	function op_row(r, key) {
		const d = day(r.date);
		const note = purpose(r.purpose);
		const title = r.counterparty_name || note || r.kind_label || "Операція";
		const extra = r.counterparty_name && note ? note : "";
		return `<li data-op="${esc(key)}"><span class="fop-ava ${r.sign > 0 ? "is-in" : "is-out"}">${icon(KIND_ICON[r.kind] || (r.sign > 0 ? "plus" : "minus"))}</span>
			<span class="fop-li-main"><b>${esc(title)}</b><small>${d.getDate()} ${MONTHS_OF[d.getMonth()]} · ${esc(r.kind_label)} · ${esc(r.bank ? bank_of(r.account_name) : "каса")}</small>
			${extra ? `<small class="fop-op-purpose">${esc(extra)}</small>` : ""}</span>
			<span class="fop-li-end"><b class="${r.sign > 0 ? "is-good" : ""}">${r.sign > 0 ? "+" : "−"}${esc(money(r.amount, r.currency))}</b></span></li>`;
	}

	const CURRENCIES = ["UAH", "USD", "EUR", "PLN", "GBP"];

	function add_income() {
		const d = new frappe.ui.Dialog({
			title: "Додати дохід",
			fields: [
				{ fieldname: "amount", fieldtype: "Currency", label: "Сума", reqd: 1, onchange: explain },
				{ fieldname: "currency", fieldtype: "Select", label: "Валюта", options: CURRENCIES.join("\n"), default: "UAH", onchange: explain },
				{ fieldname: "payment", fieldtype: "Select", label: "Як отримано", options: [{ value: "bank", label: "На рахунок" }, { value: "cash", label: "Готівкою" }], default: "bank" },
				{ fieldname: "date", fieldtype: "Date", label: "Дата", default: frappe.datetime.get_today(), onchange: explain },
				{ fieldname: "counterparty", fieldtype: "Link", options: "Counterparty", label: "Від кого (необовʼязково)" },
				{ fieldname: "comment", fieldtype: "Data", label: "Коментар (необовʼязково)" },
				{ fieldname: "how", fieldtype: "HTML" },
			],
			primary_action_label: "Додати",
			primary_action(values) {
				d.hide();
				delete values.how;
				call("add_income", values, (r) => {
					const f = r && r.explain && r.explain.currency !== "UAH" ? ` ${r.explain.text}` : "";
					frappe.show_alert({ message: "Дохід додано в книгу." + f, indicator: "green" }, 10);
					load();
				});
			},
		});
		d.$wrapper.addClass("fop-inc-modal");
		// «як пораховано»: валютна сума в гривні за курсом НБУ на дату надходження (п. 292.15 ПКУ)
		function explain() {
			const v = d.get_values(true) || {};
			const box = d.get_field("how").$wrapper;
			if (!v.currency || v.currency === "UAH" || !v.amount) return box.html("");
			frappe.call({
				method: FOP_INCOME_METHOD + "convert",
				args: { amount: v.amount, currency: v.currency, date: v.date },
				callback: (r) => box.html(`<div class="fop-inc-how">${esc(r.message.text)}</div>`),
			});
		}
		d.show();
	}

	// «Імпорт із таблиці» (перехід з іншого сервісу): файл XLSX/CSV або вставлені рядки → перегляд → запис
	function import_dialog() {
		const COLS = {
			income: "Дата · Сума · Валюта (необовʼязково) · Від кого · Коментар · Спосіб (рахунок/готівка)",
			clients: "Назва · ЄДРПОУ/РНОКПП · IBAN · Пошта",
		};
		const d = new frappe.ui.Dialog({
			title: "Імпорт із таблиці",
			size: "large",
			fields: [
				{ fieldname: "kind", fieldtype: "Select", label: "Що переносимо", options: [{ value: "income", label: "Доходи" }, { value: "clients", label: "Клієнти" }], default: "income",
					onchange() { reset(); d.get_field("cols").$wrapper.html(`<div class="fop-muted">Колонки: ${esc(COLS[d.get_value("kind")])}</div>`); } },
				{ fieldname: "cols", fieldtype: "HTML" },
				{ fieldname: "file", fieldtype: "Attach", label: "Файл XLSX або CSV", onchange() { reset(); } },
				{ fieldname: "text", fieldtype: "Small Text", label: "або вставте рядки з таблиці", onchange() { reset(); } },
				{ fieldname: "result", fieldtype: "HTML" },
			],
			primary_action_label: "Переглянути",
			primary_action() { preview(); },
			secondary_action_label: "Завантажити шаблон",
			secondary_action() {
				frappe.call({ method: FOP_INCOME_METHOD + "import_template", args: { kind: d.get_value("kind") }, callback: (r) => {
					const a = document.createElement("a");
					a.href = URL.createObjectURL(new Blob(["\ufeff" + r.message], { type: "text/csv;charset=utf-8" }));
					a.download = d.get_value("kind") === "clients" ? "klienty.csv" : "dohody.csv";
					a.click();
				} });
			},
		});
		d.$wrapper.addClass("fop-inc-modal");
		d.get_field("cols").$wrapper.html(`<div class="fop-muted">Колонки: ${esc(COLS.income)}</div>`);
		const args = () => ({ kind: d.get_value("kind"), text: (d.get_field("text").$input.val() || "").trim() || null, file_url: d.get_value("file") || null });
		const show = (html) => d.get_field("result").$wrapper.html(html);
		let seen = null;
		function reset() {
			if (seen !== null && JSON.stringify(args()) === seen) return; // nothing changed since the preview
			seen = null;
			d.set_primary_action("Переглянути", () => preview());
			show("");
		}
		const STATUS = { ok: ["is-good", "додамо"], duplicate: ["is-none", "вже є"], error: ["is-warn", "помилка"] };
		function table(rows, kind) {
			const head = kind === "clients" ? ["Назва", "Код", "Пошта"] : ["Дата", "Від кого", "Сума", "У гривні"];
			const cell = (r) => (kind === "clients" ? [r.name, r.code, r.email] : [r.date, r.party, r.amount == null ? "" : money(r.amount, r.currency), r.amount_uah == null ? "" : money(r.amount_uah)]);
			return `<div class="fop-imp-wrap"><table class="fop-imp"><thead><tr><th>№</th>${head.map((h) => `<th>${h}</th>`).join("")}<th></th></tr></thead><tbody>${rows.slice(0, 200).map((r) =>
				`<tr class="is-${r.status}"><td>${r.row}</td>${cell(r).map((c) => `<td>${esc(c)}</td>`).join("")}<td><span class="fop-chip ${STATUS[r.status][0]}">${STATUS[r.status][1]}</span>${r.message ? `<small>${esc(r.message)}</small>` : ""}</td></tr>`).join("")}</tbody></table></div>${rows.length > 200 ? `<div class="fop-muted">Показано перші 200 з ${rows.length} рядків</div>` : ""}`;
		}
		function preview() {
			const a = args();
			if (!a.text && !a.file_url) return frappe.msgprint("Завантажте файл або вставте рядки");
			call("import_preview", a, (r) => {
				seen = JSON.stringify(a);
				const s = r.summary;
				show(`<p><b>Буде додано ${s.ok}</b>, пропущено ${s.duplicate} (вже є), з помилками ${s.error}</p>${table(r.rows, a.kind)}`);
				if (s.ok) d.set_primary_action(`Імпортувати (${s.ok})`, () => run());
			});
		}
		function run() {
			const a = args();
			call("import_run", a, (r) => {
				show(`<p class="fop-imp-done"><b>Додано ${r.added}, пропущено ${r.skipped}</b>${r.failed ? `, з помилками ${r.failed}` : ""}</p>${table(r.rows, a.kind)}`);
				d.set_primary_action("Готово", () => d.hide());
				load();
			});
		}
		d.show();
	}

	load();

	// T-3116 D4: «Додати дохід» of the home screen opens this page with the route option `add`: the dialog comes at once
	wrapper.fop_apply = () => {
		const opts = frappe.route_options || {};
		if (!opts.add) return;
		frappe.route_options = null;
		setTimeout(add_income, 0);
	};
	wrapper.fop_apply();
};

frappe.pages["fop-income"].on_page_show = function (wrapper) {
	if (wrapper.fop_apply) wrapper.fop_apply();
};
