// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// «Регламентована звітність» — one window for all the regulated reporting (user 2026-11-24: «все в одному вікні, щоб
// бухгалтер розумів які звіти йому потрібно і коли здавати, які вже здані і перегляд їх, і сформувати та відправити чи
// роздрукувати довільний звіт»): the reports of the year by deadline (what has to be filed — the reporting calendar —
// and every report created), the chosen report on the right as it is filed, with all its actions (create and fill, fill
// again, the form, print, «Подано» with the receipt, «Прийнято», a correcting one), «Створити звіт» — any report of the
// user's 1С for any period. docs/звітність/робоче-місце-регламентованої-звітності.md
const RR = "beeone_app.tax_reporting.page.regulated_reporting.regulated_reporting.";
const RR_STATUS = {
	not_created: ["Не створено", "muted"], draft: ["Чернетка", "muted"], filled: ["Заповнено", "warn"],
	checked: ["Перевірено", "ok"], signed: ["Підписано", "info"], sent: ["Подано", "info"],
	accepted: ["Прийнято", "ok"], rejected: ["Відхилено", "err"], outdated: ["Застарілий", "warn"],
	filed_elsewhere: ["Подано в попередній програмі", "info"],
};
const RR_FILED = ["signed", "sent", "accepted", "filed_elsewhere"];
const RR_PERIODS = { month: "Місяць", quarter: "Квартал", half_year: "Півріччя", nine_months: "9 місяців", year: "Рік",
	custom: "Довільний період" };
const RR_MONTHS = ["січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень",
	"жовтень", "листопад", "грудень"];

const RR_CSS = `
.rrw { display: flex; flex-direction: column; gap: 12px; }
.rrw-bar { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px; }
.rrw-bar .frappe-control, .rrw-bar .form-group { margin: 0; }
.rrw-bar .control-label, .rrw-bar .help-box { display: none !important; }
.rrw-bar .rrw-org { width: 280px; }
.rrw-bar label.rrw-l { display: block; font-size: 11px; color: var(--bo-text-2, var(--text-muted)); margin: 0 0 3px; }
.rrw-bar input.form-control { height: 32px; }
.rrw-year { display: inline-flex; align-items: center; height: 32px; border: 1px solid var(--bo-border, var(--border-color));
	border-radius: 8px; overflow: hidden; background: var(--bo-surface, var(--card-bg)); }
.rrw-year button { border: 0; background: none; width: 30px; height: 30px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-year button:hover { background: var(--bo-surface-2, var(--subtle-fg)); }
.rrw-year b { min-width: 52px; text-align: center; font-variant-numeric: tabular-nums; }
.rrw-sp { flex: 1; }
.rrw-search { width: 220px; height: 32px; }
.rrw-note { display: flex; align-items: center; gap: 12px; padding: 9px 14px; border-radius: 10px;
	border: 1px solid color-mix(in srgb, #f59e0b 45%, transparent); background: color-mix(in srgb, #f59e0b 10%, transparent); }
.rrw-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.rrw-kpi { min-width: 0; border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px; padding: 9px 14px;
	background: var(--bo-surface, var(--card-bg)); cursor: pointer; }
.rrw-kpi span { display: block; font-size: 11px; color: var(--bo-text-2, var(--text-muted)); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rrw-kpi b { font-size: 18px; font-variant-numeric: tabular-nums; }
.rrw-kpi.err b { color: #dc2626; }
.rrw-tabs { display: inline-flex; gap: 6px; flex-wrap: wrap; }
.rrw-tabs button { border: 1px solid var(--bo-border, var(--border-color)); background: var(--bo-surface, var(--card-bg));
	border-radius: 999px; padding: 4px 12px; font-size: 12px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-tabs button.on { border-color: var(--bf-accent, #2563eb); color: var(--bf-accent, #2563eb); font-weight: 600;
	background: color-mix(in srgb, var(--bf-accent, #2563eb) 10%, transparent); }
.rrw-main { display: grid; grid-template-columns: minmax(380px, 44%) minmax(0, 1fr); gap: 12px; align-items: start; }
.rrw-list, .rrw-pane { border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px;
	background: var(--bo-surface, var(--card-bg)); }
.rrw-list { max-height: calc(100vh - 330px); min-height: 300px; overflow: auto; }
.rrw-row { display: grid; grid-template-columns: 92px minmax(0, 1fr) auto; gap: 2px 10px; padding: 9px 12px;
	border-bottom: 1px solid var(--bo-row-line, #f1f5f9); cursor: pointer; }
.rrw-row:hover { background: var(--bo-surface-2, #f4f6fa); }
.rrw-row.on { background: color-mix(in srgb, var(--bf-accent, #2563eb) 9%, transparent); box-shadow: inset 3px 0 0 var(--bf-accent, #2563eb); }
.rrw-row.late { box-shadow: inset 3px 0 0 #dc2626; } .rrw-row.soon { box-shadow: inset 3px 0 0 #f59e0b; }
.rrw-row .d { font-variant-numeric: tabular-nums; }
.rrw-row .dd { font-size: 11px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-row .dd.late { color: #dc2626; } .rrw-row .dd.soon { color: #b45309; }
.rrw-row .t { font-weight: 500; overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.rrw-row .p { font-size: 12px; color: var(--bo-text-2, var(--text-muted)); grid-column: 2; }
.rrw-row .s { grid-column: 3; grid-row: 1 / span 2; text-align: right; display: flex; flex-direction: column; align-items: flex-end; gap: 3px; }
.rrw-row .m { font-size: 12px; font-variant-numeric: tabular-nums; }
.rrw-month { padding: 6px 12px; font-size: 11px; text-transform: uppercase; letter-spacing: .04em; color: var(--bo-text-2, var(--text-muted));
	background: var(--bo-th-band, var(--subtle-fg)); position: sticky; top: 0; z-index: 1; }
.rrw-chip { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 11px; font-weight: 500; white-space: nowrap; }
.rrw-chip.ok { background: color-mix(in srgb, #16a34a 15%, transparent); color: #15803d; }
.rrw-chip.warn { background: color-mix(in srgb, #f59e0b 18%, transparent); color: #b45309; }
.rrw-chip.err { background: color-mix(in srgb, #dc2626 15%, transparent); color: #dc2626; }
.rrw-chip.info { background: color-mix(in srgb, #2563eb 15%, transparent); color: #2563eb; }
.rrw-chip.muted { background: color-mix(in srgb, #64748b 14%, transparent); color: var(--bo-text-2, var(--text-muted)); }
.rrw-empty { padding: 40px 20px; text-align: center; color: var(--bo-text-2, var(--text-muted)); }
.rrw-pane { position: sticky; top: 8px; max-height: calc(100vh - 230px); display: flex; flex-direction: column; }
.rrw-pane-head { padding: 10px 14px; border-bottom: 1px solid var(--bo-border, var(--border-color)); display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.rrw-pane-head .rrw-back { display: none; }
.rrw-pane-body { overflow: auto; padding: 12px 16px; min-width: 0; }
.rrw-main > * { min-width: 0; }
.rrw-view-tabs { display: inline-flex; margin-left: auto; border: 1px solid var(--bo-border, var(--border-color)); border-radius: 8px; overflow: hidden; }
.rrw-view-tabs button { border: 0; background: none; padding: 3px 10px; font-size: 12px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-view-tabs button.on { background: color-mix(in srgb, var(--bf-accent, #2563eb) 12%, transparent); color: var(--bf-accent, #2563eb); font-weight: 600; }
.rrw-blank { background: #fff; color: #000; padding: 4px; }
.rrw-blank .hf-blank-page { padding: 6px 0 18px; border-bottom: 1px dashed #cbd5e1; margin-bottom: 10px; }
.rrw-act-note { font-size: 12px; color: var(--bo-text-2, var(--text-muted)); width: 100%; }
.rrw-cat-g h5 { margin: 12px 0 4px; font-size: 11px; text-transform: uppercase; letter-spacing: .04em; color: var(--bo-text-2, var(--text-muted)); }
.rrw-cat-i { display: flex; gap: 10px; align-items: center; padding: 7px 10px; border-radius: 8px; cursor: pointer; }
.rrw-cat-i:hover { background: var(--bo-surface-2, #f4f6fa); }
.rrw-cat-i.off { cursor: default; opacity: .65; }
.rrw-cat-i .t { flex: 1; } .rrw-cat-i .n { display: block; font-size: 12px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-cat-list { max-height: 60vh; overflow: auto; }
/* a narrow window: the list, then the chosen report instead of it */
.bo-win[data-bw~="lt1024"] .rrw-main { grid-template-columns: minmax(0, 1fr); }
.bo-win[data-bw~="lt1024"] .rrw-main.show-pane .rrw-list { display: none; }
.bo-win[data-bw~="lt1024"] .rrw-main:not(.show-pane) .rrw-pane { display: none; }
.bo-win[data-bw~="lt1024"] .rrw-pane { position: static; max-height: none; }
.bo-win[data-bw~="lt1024"] .rrw-pane-head .rrw-back { display: inline-block; }
.bo-win[data-bw~="lt1024"] .rrw-list { max-height: none; }
.bo-win[data-bw~="lt720"] .rrw-kpis { grid-template-columns: 1fr 1fr; }
.bo-win[data-bw~="lt720"] .rrw-bar .rrw-org, .bo-win[data-bw~="lt720"] .rrw-search { width: 100%; }
.bo-win[data-bw~="lt720"] .rrw-bar .rrw-sp { display: none; }
.bo-win[data-bw~="lt720"] .rrw-bar .btn { flex: 1; white-space: nowrap; }
.bo-win[data-bw~="lt720"] .rrw-bar .rrw-refresh { flex: 0 0 40px; }
.bo-win[data-bw~="lt720"] .rrw-pane-body { padding: 10px; }
.bo-win[data-bw~="lt720"] .rrw-bar > div:nth-child(2), .bo-win[data-bw~="lt720"] .rrw-bar > div:nth-child(3) { flex: 1; }
`;

frappe.pages["regulated-reporting"].on_page_load = function (wrapper) {
	frappe.dom.set_style(RR_CSS, "regulated-reporting");
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Регламентована звітність"), single_column: true });
	const esc = frappe.utils.escape_html;
	const money = (v) => format_number(v || 0, null, 2);
	const day = (v) => (v ? frappe.datetime.str_to_user(v) : "");
	const state = { rows: [], setup: false, filter: "todo", year: new Date().getFullYear(), selected: null, search: "" };
	const $root = $(`<div class="rrw">
		<div class="rrw-bar">
			<div class="rrw-org"><label class="rrw-l">${__("Організація")}</label><div class="rrw-org-c"></div></div>
			<div><label class="rrw-l">${__("Рік (строки подання)")}</label><div class="rrw-year"><button type="button" data-y="-1">‹</button><b></b><button type="button" data-y="1">›</button></div></div>
			<div><label class="rrw-l">${__("Пошук")}</label><input class="form-control rrw-search" placeholder="${__("Звіт або період")}"></div>
			<div class="rrw-sp"></div>
			<button type="button" class="btn btn-default btn-sm rrw-refresh" title="${__("Оновити")}">${frappe.utils.icon("refresh-cw", "sm")}</button>
			<button type="button" class="btn btn-default btn-sm rrw-fill-all">${__("Заповнити неподане")}</button>
			<button type="button" class="btn btn-primary btn-sm rrw-new">${__("+ Створити звіт")}</button>
		</div>
		<div class="rrw-setup"></div>
		<div class="rrw-kpis"></div>
		<div class="rrw-tabs"></div>
		<div class="rrw-main"><div class="rrw-list"></div><div class="rrw-pane"><div class="rrw-empty">${__("Виберіть звіт у списку")}</div></div></div>
	</div>`).appendTo(page.body);

	const org = frappe.ui.form.make_control({ parent: $root.find(".rrw-org-c"), render_input: true,
		df: { fieldtype: "Link", options: "Organization", fieldname: "organization", change: () => load() } });

	// ------------------------------------------------------------ the list

	const filed = (r) => RR_FILED.includes(r.status) || !!r.before_beeone_app;
	const FILTERS = {
		todo: [__("До подання"), (r) => !filed(r) && r.source === "calendar"],
		late: [__("Прострочені"), (r) => !filed(r) && r.source === "calendar" && r.days_left < 0],
		filed: [__("Подані"), (r) => filed(r)],
		created: [__("Створені звіти"), (r) => !!r.report],
		all: [__("Усі"), () => true],
	};
	const key = (r) => r.report || `${r.report_kind}|${r.periodicity}|${r.year}|${r.period_number}`;

	function visible() {
		const q = state.search.toLowerCase();
		return state.rows.filter(FILTERS[state.filter][1])
			.filter((r) => !q || `${r.item} ${r.period_label}`.toLowerCase().includes(q));
	}

	function draw() {
		const rows = state.rows;
		const todo = rows.filter(FILTERS.todo[1]);
		const late = rows.filter(FILTERS.late[1]);
		const next = todo.find((r) => r.days_left >= 0);
		const pay = todo.reduce((s, r) => s + (r.amount_to_pay || 0), 0);
		const done = rows.filter(filed).length;
		$root.find(".rrw-year b").text(state.year);
		$root.find(".rrw-kpis").html(`
			<div class="rrw-kpi${late.length ? " err" : ""}" data-f="late"><span>${__("Прострочено")}</span><b>${late.length}</b></div>
			<div class="rrw-kpi" data-f="todo"><span>${__("Найближчий строк")}${next ? " · " + esc(next.item) : ""}</span><b>${next ? day(next.deadline) : "—"}</b></div>
			<div class="rrw-kpi" data-f="todo"><span>${__("Подати ще")} · ${__("до сплати")} ${money(pay)}</span><b>${todo.length}</b></div>
			<div class="rrw-kpi" data-f="filed"><span>${__("Подано за рік")}</span><b>${done}</b></div>`);
		$root.find(".rrw-tabs").html(Object.entries(FILTERS).map(([k, [label, fn]]) =>
			`<button type="button" data-f="${k}" class="${k === state.filter ? "on" : ""}">${esc(label)} ${rows.filter(fn).length}</button>`).join(""));
		$root.find(".rrw-setup").html(state.setup
			? `<div class="rrw-note"><div><b>${__("Налаштуйте подання звітності")}</b> — <span class="text-muted">${__("код органу ДПС і підписант потрапляють у звіти автоматично")}</span></div><div class="rrw-sp"></div><button type="button" class="btn btn-default btn-xs rrw-setup-btn">${__("Налаштувати")}</button></div>` : "");
		const list = visible();
		if (!list.length) {
			$root.find(".rrw-list").html(`<div class="rrw-empty">${state.filter === "todo" ? __("Усе подано — звітів до подання в цьому році немає") : __("Немає звітів")}</div>`);
			return;
		}
		let month = "";
		$root.find(".rrw-list").html(list.map((r) => {
			const [label, tone] = RR_STATUS[r.status] || [r.status, "muted"];
			const done = filed(r);
			const cls = !done && r.source === "calendar" && r.days_left < 0 ? "late" : !done && r.source === "calendar" && r.days_left <= 7 ? "soon" : "";
			const days = done || r.source !== "calendar" ? "" : r.days_left < 0 ? __("прострочено {0} дн.", [-r.days_left])
				: r.days_left === 0 ? __("сьогодні") : __("через {0} дн.", [r.days_left]);
			const m = (r.deadline || "").slice(0, 7);
			const head = m !== month ? `<div class="rrw-month">${m ? esc(RR_MONTHS[+m.slice(5, 7) - 1] + " " + m.slice(0, 4)) : ""}</div>` : "";
			month = m;
			const sum = r.report && (r.amount_to_pay || r.amount_refund)
				? `<span class="m">${r.amount_to_pay ? __("сплатити") + " " + money(r.amount_to_pay) : __("повернення") + " " + money(r.amount_refund)}</span>` : "";
			return `${head}<div class="rrw-row ${cls}${key(r) === state.selected ? " on" : ""}" data-k="${esc(key(r))}">
				<div><div class="d">${day(r.deadline)}</div><div class="dd ${cls}">${esc(days)}</div></div>
				<div><div class="t">${esc(r.item)}</div><div class="p">${esc(r.period_label)}${r.report_type === "correcting" ? " · " + __("уточнюючий") : ""}${r.filed_on ? " · " + __("подано") + " " + day(r.filed_on) : ""}</div></div>
				<div class="s"><span class="rrw-chip ${tone}">${esc(__(label))}</span>${sum}</div></div>`;
		}).join(""));
	}

	function load(select) {
		if (!org.get_value()) return Promise.resolve();
		return frappe.xcall(RR + "overview", { organization: org.get_value(), year: state.year }).then((r) => {
			state.rows = r.rows || [];
			state.setup = !!r.setup_missing;
			if (select) state.selected = select;
			draw();
			const row = state.rows.find((x) => key(x) === state.selected);
			if (row) show(row, true);
			else if (!select) pane_empty();
		});
	}

	// ------------------------------------------------------------ the chosen report

	const $pane = () => $root.find(".rrw-pane");
	const pane_empty = () => $pane().html(`<div class="rrw-empty">${__("Виберіть звіт у списку, щоб переглянути, заповнити, роздрукувати чи подати")}</div>`);
	const back = `<button type="button" class="btn btn-default btn-xs rrw-back">← ${__("До списку")}</button>`;

	function show(row, keep_scroll) {
		state.selected = key(row);
		$root.find(".rrw-row").removeClass("on").filter(`[data-k="${CSS.escape(state.selected)}"]`).addClass("on");
		$root.find(".rrw-main").addClass("show-pane");
		if (!row.report) {
			const before = row.status === "filed_elsewhere";
			$pane().html(`<div class="rrw-pane-head">${back}<b style="flex:1">${esc(row.item)}</b></div>
				<div class="rrw-pane-body"><p><b>${esc(row.period_label)}</b> · ${__("строк подання")} ${day(row.deadline)}${row.payment_deadline ? " · " + __("строк сплати") + " " + day(row.payment_deadline) : ""}</p>
				<p class="text-muted">${before ? __("Звіт за цей період подано в попередній програмі (1С). Можна заповнити його в BeeOne, щоб звірити дані.") : __("Звіт ще не створено. BeeOne заповнить його з даних обліку й перевірить.")}</p>
				<button type="button" class="btn btn-primary btn-sm rrw-create">${before ? __("Заповнити для звірки") : __("Створити і заповнити")}</button></div>`);
			$pane().find(".rrw-create").on("click", () => create_row(row));
			return;
		}
		const body = keep_scroll ? $pane().find(".rrw-pane-body").scrollTop() : 0;
		frappe.xcall(RR + "preview", { report: row.report }).then((p) => {
			if (state.selected !== key(row)) return;
			state.preview = p;
			const b = (cls, label, primary) => `<button type="button" class="btn ${primary ? "btn-primary" : "btn-default"} btn-xs ${cls}">${label}</button>`;
			$pane().html(`<div class="rrw-pane-head">${back}
				${p.can_fill ? b("rrw-fill", __("Заповнити все")) : ""}
				${b("rrw-form", __("Відкрити форму"))}
				${b("rrw-print", __("Друк"))}
				${p.can_send ? b("rrw-send", __("Підписати й надіслати в ДПС"), true) : ""}
				${b("rrw-xml", __("XML"))}
				${p.can_file ? b("rrw-file", p.can_send ? __("Подано іншим способом…") : __("Подано…")) : ""}
				${p.can_accept ? b("rrw-accept", __("Прийнято…"), true) : ""}
				${p.can_correct ? b("rrw-correct", __("Уточнюючий")) : ""}
				<div class="rrw-act-note">${p.filed_on ? __("Подано {0}", [day(p.filed_on)]) + (p.dps_reg_number ? ", " + __("квитанція № {0}", [esc(p.dps_reg_number)]) : "") : p.can_send && p.send_problem ? `<span class="text-warning">${esc(p.send_problem.text)}</span>` + (p.send_problem.setting ? ` · <a href="#" class="rrw-setting" data-name="${esc(p.send_problem.setting)}">${__("Відкрити налаштування")}</a>` : "") + ". " + __("До того подайте звіт в Електронному кабінеті ДПС (XML) і позначте «Подано іншим способом» з номером квитанції") : p.can_send ? __("Звіт буде підписано КЕП організації на сервері й надіслано в Електронний кабінет ДПС; квитанції надійдуть автоматично") : ""}</div>
				<div class="rrw-view-tabs"><button type="button" data-v="blank" class="${state.view !== "data" ? "on" : ""}">${__("Бланк")}</button><button type="button" data-v="data" class="${state.view === "data" ? "on" : ""}">${__("Дані й перевірки")}</button></div>
				</div><div class="rrw-pane-body"></div>`);
			show_view(p);
			$pane().find(".rrw-pane-body").scrollTop(body);
		});
	}

	// the report as it is filed (its approved blank, scaled to the pane) or the data with the checks
	function show_view(p) {
		const $body = $pane().find(".rrw-pane-body");
		$pane().find(".rrw-view-tabs button").each(function () { $(this).toggleClass("on", this.dataset.v === (state.view || "blank")); });
		if (state.view === "data") { $body.html(p.html); return; }
		const draw = (html) => {
			$body.html(`<div class="rrw-blank">${html}</div>`);
			const width = $body.width() - 8;
			$body.find(".hf-blank-page").each(function () {
				const wide = Math.max(this.scrollWidth, ...[...this.querySelectorAll("table")].map((t) => t.scrollWidth));
				if (wide > width) this.style.zoom = String(width / wide);
			});
		};
		if (state.blank && state.blank.name === p.name) return draw(state.blank.html);
		$body.html(`<div class="rrw-empty">${__("Бланк…")}</div>`);
		frappe.xcall(RR + "print_html", { report: p.name }).then((r) => {
			state.blank = { name: p.name, html: r.html };
			if (state.preview && state.preview.name === p.name && state.view !== "data") draw(r.html);
		});
	}

	function create_row(row) {
		frappe.call({ method: RR + "create_and_fill", freeze: true, freeze_message: __("Заповнення і перевірка: {0}", [row.item]),
			args: { organization: org.get_value(), report_kind: row.report_kind, periodicity: row.periodicity, year: row.year,
				period_number: row.period_number, report: row.report || null } })
			.then((r) => { frappe.show_alert({ message: __("Звіт заповнено і перевірено"), indicator: "green" }); load(r.message); });
	}

	// «Друк»: the report on its approved blank (the forms of 1С), the form of the screen for a kind without a blank
	function print_report() {
		frappe.xcall(RR + "print_html", { report: state.preview.name }).then((p) => print_html(p));
	}

	function print_html(p) {
		const frame = document.createElement("iframe");
		frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
		document.body.appendChild(frame);
		const doc = frame.contentWindow.document;
		doc.open();
		doc.write(`<!doctype html><html><head><meta charset="utf-8"><title>${esc(p.title)} ${esc(p.name)}</title>
			<style>@page{size:A4;margin:${p.blank ? "8mm" : "12mm"}} body{margin:0;font-family:Inter,"Segoe UI",Arial,sans-serif;color:#0f172a;font-size:12px}
			.hf-blank-page{padding:0!important} @page land{size:A4 landscape;margin:8mm} .hf-land{page:land}
			.rr-view .rr-scroll{max-height:none!important;overflow:visible!important} tr{page-break-inside:avoid}</style></head><body>${p.html}</body></html>`);
		doc.close();
		setTimeout(() => {
			// a blank wider than A4 (1С measures its columns in its own units) is scaled to the page width; a wide one
			// (Д1 of the Податковий розрахунок, the register of tax invoices) prints on a landscape page
			const portrait = 733, landscape = 1062;  // A4 − 2 × 8 mm at 96 dpi
			doc.querySelectorAll(".hf-blank-page").forEach((page) => {
				const t = page.querySelector("table") || page;
				const width = Math.max(t.scrollWidth, t.offsetWidth);
				const land = width > landscape;  // the same rule as fit_pages() in blanks/values.py
				if (land) page.classList.add("hf-land");
				const room = land ? landscape : portrait;
				if (width > room) page.style.zoom = String(room / width);
			});
			frame.contentWindow.focus();
			frame.contentWindow.print();
			setTimeout(() => frame.remove(), 1000);
		}, 300);
	}

	function file_report(accepted) {
		const p = state.preview;
		const d = new frappe.ui.Dialog({
			title: accepted ? __("Звіт прийнято") : __("Звіт подано"),
			fields: [
				{ fieldname: "filed_on", fieldtype: "Date", label: __("Дата подання"), reqd: 1, default: p.filed_on || frappe.datetime.get_today() },
				{ fieldname: "dps_reg_number", fieldtype: "Data", label: __("Реєстраційний номер квитанції"), default: p.dps_reg_number || "" },
				{ fieldname: "accepted", fieldtype: "Check", label: __("Квитанція № 2: звіт прийнято"), default: accepted ? 1 : 0 },
				{ fieldname: "hint", fieldtype: "HTML", options: `<div class="text-muted small">${__("Звіт буде проведено (розрахунки з бюджетом) і закрито для змін; виправлення — уточнюючим звітом.")}</div>` },
			],
			primary_action_label: __("Зберегти"),
			primary_action(v) {
				d.hide();
				frappe.xcall(RR + "mark_filed", { report: p.name, ...v }).then(() => {
					frappe.show_alert({ message: v.accepted ? __("Позначено: прийнято") : __("Позначено: подано"), indicator: "green" });
					load(p.name);
				});
			},
		});
		d.show();
	}

	// ------------------------------------------------------------ «Створити звіт»: every report of the user's 1С

	function new_report() {
		frappe.xcall(RR + "catalog", { organization: org.get_value() }).then((groups) => {
			const d = new frappe.ui.Dialog({ title: __("Створити звіт"), size: "large",
				fields: [{ fieldname: "q", fieldtype: "Data", placeholder: __("Пошук: ПДВ, баланс, 4ДФ, 1-ПВ…") }, { fieldname: "list", fieldtype: "HTML" }] });
			const items = [];
			const render = (q) => {
				q = (q || "").toLowerCase();
				d.fields_dict.list.$wrapper.html(`<div class="rrw-cat-list">${groups.map((g) => {
					const its = g.items.filter((i) => !q || `${i.title} ${i.note}`.toLowerCase().includes(q));
					if (!its.length) return "";
					return `<div class="rrw-cat-g"><h5>${esc(g.group)}</h5>${its.map((i) => {
						items.push(i);
						const n = items.length - 1;
						const off = !i.kind && !i.route;
						const tail = i.kind ? (i.last ? `<span class="rrw-chip muted">${esc(i.last.period_label)}</span>` : "")
							: i.route ? `<span class="rrw-chip info">${__("відкрити")}</span>` : `<span class="rrw-chip muted">${__("не подається")}</span>`;
						return `<div class="rrw-cat-i${off ? " off" : ""}" data-i="${n}"><div class="t">${esc(i.title)}<span class="n">${esc(i.note || (i.periodicity ? __(RR_PERIODS[i.periodicity]) + (i.recipient ? " · " + i.recipient : "") : ""))}</span></div>${tail}</div>`;
					}).join("")}</div>`;
				}).join("") || `<div class="rrw-empty">${__("Нічого не знайдено")}</div>`}</div>`);
			};
			render("");
			d.fields_dict.q.$input.on("input", function () { items.length = 0; render(this.value); });
			d.fields_dict.list.$wrapper.on("click", ".rrw-cat-i:not(.off)", function () {
				const it = items[+this.dataset.i];
				d.hide();
				if (it.kind) period_dialog(it);
				else frappe.set_route(...(it.route.includes("/") ? it.route.split("/") : [it.route]));
			});
			d.show();
			setTimeout(() => d.fields_dict.q.$input.trigger("focus"), 200);
		});
	}

	function last_period(periodicity) {
		const t = frappe.datetime.str_to_obj(frappe.datetime.get_today());
		const m = t.getMonth() + 1, y = t.getFullYear();
		if (periodicity === "month") return m === 1 ? [y - 1, 12] : [y, m - 1];
		if (periodicity === "quarter") { const q = Math.ceil(m / 3) - 1; return q ? [y, q] : [y - 1, 4]; }
		return [y - 1, 1];
	}

	function period_dialog(item) {
		const periodicity = item.periodicity || "year";
		const [year, number] = last_period(periodicity);
		const numbers = periodicity === "month" ? RR_MONTHS.map((n, i) => ({ value: String(i + 1), label: n }))
			: periodicity === "quarter" ? [1, 2, 3, 4].map((q) => ({ value: String(q), label: __("{0} квартал", [q]) })) : null;
		const correcting = /Уточню/.test(item.title);
		const d = new frappe.ui.Dialog({ title: item.title, fields: [
			{ fieldname: "custom_from", fieldtype: "Date", label: __("Період з"), reqd: periodicity === "custom", hidden: periodicity !== "custom", default: frappe.datetime.month_start() },
			{ fieldname: "custom_to", fieldtype: "Date", label: __("по"), reqd: periodicity === "custom", hidden: periodicity !== "custom", default: frappe.datetime.month_end() },
			{ fieldname: "year", fieldtype: "Int", label: __("Рік"), default: year, hidden: periodicity === "custom" },
			{ fieldname: "period_number", fieldtype: "Select", label: __(RR_PERIODS[periodicity]), options: numbers || [], default: String(number), hidden: !numbers },
			{ fieldname: "report_type", fieldtype: "Select", label: __("Тип звіту"), default: correcting ? "correcting" : "original",
				options: [{ value: "original", label: __("Звітний") }, { value: "new_original", label: __("Звітний новий") }, { value: "correcting", label: __("Уточнюючий") }] },
			{ fieldname: "hint", fieldtype: "HTML", options: `<div class="text-muted small">${esc(item.note || "")}</div>` },
		], primary_action_label: __("Створити і заповнити"), primary_action(v) {
			d.hide();
			frappe.call({ method: RR + "create_report", freeze: true, freeze_message: __("Заповнення і перевірка: {0}", [item.title]),
				args: { organization: org.get_value(), report_kind: item.kind, periodicity, year: v.year, period_number: v.period_number || 1,
					period_from: v.custom_from, period_to: v.custom_to, report_type: v.report_type || "original" } })
				.then((r) => {
					frappe.show_alert({ message: __("Звіт заповнено і перевірено"), indicator: "green" });
					const y = periodicity === "custom" ? +String(v.custom_from).slice(0, 4) : +v.year;
					if (y && y !== state.year && y + 1 !== state.year) state.year = y;
					state.filter = "created";
					load(r.message);
				});
		} });
		d.show();
	}

	// ------------------------------------------------------------ events

	$root.on("click", ".rrw-row", function () {
		const row = state.rows.find((r) => key(r) === this.dataset.k);
		if (row) show(row);
	});
	$root.on("click", ".rrw-tabs button, .rrw-kpi", function () { state.filter = this.dataset.f; draw(); });
	$root.on("click", ".rrw-year button", function () { state.year += +this.dataset.y; state.selected = null; load(); });
	$root.on("input", ".rrw-search", frappe.utils.debounce(function () { state.search = this.value || ""; draw(); }, 150));
	$root.on("click", ".rrw-refresh", () => load(state.selected));
	$root.on("click", ".rrw-new", () => new_report());
	$root.on("click", ".rrw-back", () => $root.find(".rrw-main").removeClass("show-pane"));
	$root.on("click", ".rrw-setup-btn", () => frappe.new_doc("Reporting Setting", { organization: org.get_value() }));
	$root.on("click", ".rrw-fill", () => (state.blank = null) || frappe.call({ method: RR + "fill_report", args: { report: state.preview.name }, freeze: true,
		freeze_message: __("Заповнення і перевірка…") }).then(() => { frappe.show_alert({ message: __("Звіт заповнено і перевірено"), indicator: "green" }); load(state.preview.name); }));
	$root.on("click", ".rrw-form", () => frappe.set_route("Form", "Regulated Report", state.preview.name));
	$root.on("click", ".rrw-print", () => print_report());
	$root.on("click", ".rrw-view-tabs button", function () { state.view = this.dataset.v; show_view(state.preview); });
	$root.on("click", ".rrw-file", () => file_report(false));
	$root.on("click", ".rrw-xml", () => window.open(`/api/method/beeone_app.tax_reporting.xml_export.download_xml?name=${encodeURIComponent(state.preview.name)}`));
	$root.on("click", ".rrw-setting", function (e) { e.preventDefault(); frappe.set_route("Form", "Reporting Setting", this.dataset.name); });
	$root.on("click", ".rrw-send", () => {
		const p = state.preview;
		if (p.send_problem) return frappe.msgprint({ title: __("Подання в ДПС"), indicator: "orange", message: esc(p.send_problem.text) });
		frappe.confirm(__("Підписати звіт КЕП організації і надіслати в ДПС? Звіт буде проведено (розрахунки з бюджетом)."), () =>
			frappe.call({ method: RR + "send_to_dps", args: { report: p.name }, freeze: true, freeze_message: __("Підпис і надсилання в ДПС…") })
				.then((r) => {
					const rejected = r.message && r.message.status === "rejected";
					frappe.show_alert({ message: rejected ? __("ДПС не прийняла звіт") : __("Звіт надіслано в ДПС"), indicator: rejected ? "red" : "green" });
					load(p.name);
				}, () => load(p.name)));
	});
	$root.on("click", ".rrw-accept", () => file_report(true));
	$root.on("click", ".rrw-correct", () => frappe.confirm(__("Створити уточнюючий звіт за цей період?"), () =>
		frappe.call({ method: RR + "make_correcting", args: { report: state.preview.name }, freeze: true }).then((r) => { state.filter = "created"; load(r.message); })));
	$root.on("click", ".rrw-fill-all", () => {
		const todo = state.rows.filter(FILTERS.todo[1]);
		if (!todo.length) return frappe.show_alert({ message: __("Усі звіти року подано"), indicator: "green" });
		frappe.confirm(__("Створити й заповнити {0} неподаних звітів {1} року?", [todo.length, state.year]), () =>
			frappe.call({ method: RR + "fill_period", args: { organization: org.get_value(), date_from: `${state.year}-01-01`, date_to: `${state.year}-12-31` },
				freeze: true, freeze_message: __("Заповнення звітів…") }).then((r) => {
				const res = r.message || {};
				if ((res.failed || []).length) {
					frappe.msgprint({ title: __("Заповнено {0}, не вдалося {1}", [res.done.length, res.failed.length]), indicator: "orange",
						message: res.failed.map((f) => `<b>${esc(f.item)}, ${esc(f.period)}</b>: ${esc(f.error)}`).join("<br>") });
				} else frappe.show_alert({ message: __("Заповнено звітів: {0}", [res.done.length]), indicator: "green" });
				load(state.selected);
			}));
	});

	frappe.xcall(RR + "defaults").then((d) => { org.set_value(d.organization); setTimeout(() => load(), 50); });
};
