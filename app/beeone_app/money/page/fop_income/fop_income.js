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
	const SOURCE = { "Банк": ["landmark", "з банку"], "Вручну": ["wallet", "на рахунок"], "Каса": ["cash", "готівка"] };

	const now = new Date();
	const q0 = new Date(now.getFullYear(), Math.floor(now.getMonth() / 3) * 3, 1);
	const PERIODS = [
		{ key: "q", label: "Цей квартал", from: q0, to: now },
		{ key: "pq", label: "Минулий квартал", from: new Date(q0.getFullYear(), q0.getMonth() - 3, 1), to: new Date(q0.getFullYear(), q0.getMonth(), 0) },
		{ key: "y", label: `${now.getFullYear()} рік`, from: new Date(now.getFullYear(), 0, 1), to: now },
		{ key: "py", label: `${now.getFullYear() - 1} рік`, from: new Date(now.getFullYear() - 1, 0, 1), to: new Date(now.getFullYear() - 1, 11, 31) },
	];
	let period = PERIODS[0];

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
				<div class="fop-seg fop-periods">${PERIODS.map((p) => `<button type="button" data-p="${p.key}" class="${p === period ? "is-on" : ""}">${esc(p.label)}</button>`).join("")}</div>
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
					<div><button class="fop-btn fop-btn--primary" data-act="add">${icon("plus")}<span>Додати дохід</span></button> <button class="fop-btn" data-route="fop-bank">${icon("landmark")}<span>Підключити банк</span></button></div></div>`}`);

		const all = {};
		feed.rows.forEach((r) => (all[r.name] = r));
		root.find("[data-p]").on("click", function () { period = PERIODS.find((p) => p.key === this.dataset.p); load(); });
		root.find('[data-act="add"]').on("click", add_income);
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
		root.find("[data-open]").on("click", function () {
			const row = all[this.dataset.open];
			if (row && row.document) frappe.set_route("Form", row.document_type, row.document);
		});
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
		call("get_feed", { date_from: ymd(period.from), date_to: ymd(period.to) }, render);
	}

	function add_income() {
		const d = new frappe.ui.Dialog({
			title: "Додати дохід",
			fields: [
				{ fieldname: "amount", fieldtype: "Currency", label: "Сума, ₴", reqd: 1 },
				{ fieldname: "payment", fieldtype: "Select", label: "Як отримано", options: [{ value: "bank", label: "На рахунок" }, { value: "cash", label: "Готівкою" }], default: "bank" },
				{ fieldname: "date", fieldtype: "Date", label: "Дата", default: frappe.datetime.get_today() },
				{ fieldname: "counterparty", fieldtype: "Link", options: "Counterparty", label: "Від кого (необовʼязково)" },
			],
			primary_action_label: "Додати",
			primary_action(values) {
				d.hide();
				call("add_income", values, () => { frappe.show_alert({ message: "Дохід додано в книгу", indicator: "green" }); load(); });
			},
		});
		d.show();
	}

	load();
};
