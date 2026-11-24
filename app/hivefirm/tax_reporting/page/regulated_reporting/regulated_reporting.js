// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Регламентована звітність» (user 2026-11-24): the reports the organization files in the period with their deadlines
// and states, one action a row and «Заповнити все за період». The obligations come from the reporting calendar; a
// report is filled by the document command «Заповнити все» (tax_reporting.fill).
const RR = "hivefirm.tax_reporting.page.regulated_reporting.regulated_reporting.";
const RR_STATUS = {
	not_created: ["Не створено", "muted"], draft: ["Чернетка", "muted"], filled: ["Заповнено", "warn"],
	checked: ["Перевірено", "ok"], signed: ["Підписано", "info"], sent: ["Надіслано", "info"],
	accepted: ["Прийнято", "ok"], rejected: ["Відхилено", "err"], outdated: ["Застарілий", "warn"],
	filed_elsewhere: ["Подано в попередній програмі", "info"],
};
const RR_FILED = ["signed", "sent", "accepted", "filed_elsewhere"];

const RR_CSS = `
.rrw { display: flex; flex-direction: column; gap: 14px; }
.rrw-bar { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px; }
.rrw-bar .frappe-control { margin: 0; }
.rrw-bar .control-label, .rrw-bar .help-box { display: none !important; }
.rrw-bar .form-group { margin: 0; }
.rrw-bar .rrw-org { width: 280px; } .rrw-bar .rrw-date { width: 140px; }
.rrw-bar label.rrw-l { display: block; font-size: 11px; color: var(--bo-text-2, var(--text-muted)); margin: 0 0 3px; }
.rrw-bar input.form-control { height: 32px; }
.rrw-bar .rrw-sp { flex: 1; }
.rrw-check { display: inline-flex; align-items: center; gap: 6px; height: 32px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; }
.rrw-kpi { border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px; padding: 10px 14px;
	background: var(--bo-surface, var(--card-bg)); }
.rrw-kpi span { display: block; font-size: 11px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-kpi b { font-size: 18px; font-variant-numeric: tabular-nums; }
.rrw-kpi.err b { color: #dc2626; }
.rrw-note { display: flex; align-items: center; gap: 12px; padding: 10px 14px; border-radius: 10px;
	border: 1px solid color-mix(in srgb, #f59e0b 45%, transparent); background: color-mix(in srgb, #f59e0b 10%, transparent); }
.rrw-note .rrw-sp { flex: 1; }
.rrw-table-wrap { border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px; overflow: auto;
	background: var(--bo-surface, var(--card-bg)); }
.rrw-table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
.rrw-table th { position: sticky; top: 0; background: var(--bo-th-band, var(--subtle-fg)); font-weight: 500; text-align: left;
	padding: 7px 10px; color: var(--bo-text-2, var(--text-muted)); border-bottom: 1px solid var(--bo-border, var(--border-color)); white-space: nowrap; }
.rrw-table td { padding: 7px 10px; border-bottom: 1px solid var(--bo-row-line, #f1f5f9); vertical-align: middle; }
.rrw-table td.num, .rrw-table th.num { text-align: right; white-space: nowrap; }
.rrw-table tr.is-open { cursor: pointer; }
.rrw-table tr.is-open:hover td { background: var(--bo-surface-2, #f4f6fa); }
.rrw-table tr.late td:first-child { box-shadow: inset 3px 0 0 #dc2626; }
.rrw-table tr.soon td:first-child { box-shadow: inset 3px 0 0 #f59e0b; }
.rrw-days { font-size: 11px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-days.late { color: #dc2626; } .rrw-days.soon { color: #b45309; }
.rrw-chip { display: inline-block; padding: 1px 8px; border-radius: 999px; font-size: 11px; font-weight: 500; }
.rrw-chip.ok { background: color-mix(in srgb, #16a34a 15%, transparent); color: #15803d; }
.rrw-chip.warn { background: color-mix(in srgb, #f59e0b 18%, transparent); color: #b45309; }
.rrw-chip.err { background: color-mix(in srgb, #dc2626 15%, transparent); color: #dc2626; }
.rrw-chip.info { background: color-mix(in srgb, #2563eb 15%, transparent); color: #2563eb; }
.rrw-chip.muted { background: color-mix(in srgb, #64748b 14%, transparent); color: var(--bo-text-2, var(--text-muted)); }
.rrw-empty { padding: 32px; text-align: center; color: var(--bo-text-2, var(--text-muted)); }
.rrw-act { white-space: nowrap; text-align: right; }
.rrw-tabs { display: inline-flex; background: var(--bo-surface-2, var(--subtle-fg)); border: 1px solid var(--bo-border, var(--border-color));
	border-radius: 9px; padding: 2px; align-self: flex-start; }
.rrw-tabs button { border: 0; background: none; padding: 5px 14px; border-radius: 7px; font-size: 13px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-tabs button.on { background: var(--bo-surface, var(--card-bg)); color: var(--bo-text, var(--text-color)); font-weight: 600;
	box-shadow: 0 1px 2px rgb(15 23 42 / .12); }
.rrw-cat { display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 14px; align-items: start; }
.rrw-grp { border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px; background: var(--bo-surface, var(--card-bg)); }
.rrw-grp h4 { margin: 0; padding: 10px 14px; font-size: 13px; font-weight: 600; border-bottom: 1px solid var(--bo-border, var(--border-color)); }
.rrw-it { display: grid; grid-template-columns: 1fr auto; gap: 4px 12px; padding: 9px 14px; border-bottom: 1px solid var(--bo-row-line, #f1f5f9); }
.rrw-it:last-child { border-bottom: 0; }
.rrw-it .t { font-weight: 500; }
.rrw-it .n { grid-column: 1; font-size: 12px; color: var(--bo-text-2, var(--text-muted)); }
.rrw-it .a { grid-column: 2; grid-row: 1 / span 3; align-self: center; display: flex; gap: 6px; }
.rrw-it .l { grid-column: 1; font-size: 12px; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.rrw-it .l a { cursor: pointer; }
.rrw-it.off .t { color: var(--bo-text-2, var(--text-muted)); }
.bo-win[data-bw~="lt720"] .rrw-cat { grid-template-columns: 1fr; }
/* a narrow window (a phone): the figures in two columns, every report a card */
.bo-win[data-bw~="lt720"] .rrw-kpis { grid-template-columns: 1fr 1fr; gap: 8px; }
.bo-win[data-bw~="lt720"] .rrw-kpi { padding: 8px 10px; }
.bo-win[data-bw~="lt720"] .rrw-kpi b { font-size: 16px; }
.bo-win[data-bw~="lt720"] .rrw-kpi span + span { display: none; }
.bo-win[data-bw~="lt720"] .rrw-bar .rrw-org { width: 100%; }
.bo-win[data-bw~="lt720"] .rrw-bar .rrw-date { width: calc(50% - 5px); }
.bo-win[data-bw~="lt720"] .rrw-bar .rrw-sp { display: none; }
.bo-win[data-bw~="lt720"] .rrw-fill-all { width: 100%; }
.bo-win[data-bw~="lt720"] .rrw-table-wrap { border: 0; background: none; overflow: visible; }
.bo-win[data-bw~="lt720"] .rrw-table thead { display: none; }
.bo-win[data-bw~="lt720"] .rrw-table, .bo-win[data-bw~="lt720"] .rrw-table tbody { display: block; }
.bo-win[data-bw~="lt720"] .rrw-table tr { display: grid; grid-template-columns: 1fr auto; gap: 2px 10px; padding: 10px 12px;
	margin-bottom: 8px; border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px;
	background: var(--bo-surface, var(--card-bg)); }
.bo-win[data-bw~="lt720"] .rrw-table td { display: block; padding: 0; border: 0; text-align: left; }
.bo-win[data-bw~="lt720"] .rrw-table td.rrw-c-deadline { grid-column: 1; }
.bo-win[data-bw~="lt720"] .rrw-table td.rrw-c-state { grid-column: 2; grid-row: 1; text-align: right; }
.bo-win[data-bw~="lt720"] .rrw-table td.rrw-c-item { grid-column: 1 / -1; font-weight: 500; margin-top: 4px; }
.bo-win[data-bw~="lt720"] .rrw-table td.rrw-c-period { grid-column: 1 / -1; color: var(--bo-text-2, var(--text-muted)); }
.bo-win[data-bw~="lt720"] .rrw-table td.num:empty, .bo-win[data-bw~="lt720"] .rrw-table td.rrw-c-pay:empty { display: none; }
.bo-win[data-bw~="lt720"] .rrw-table td.num::before, .bo-win[data-bw~="lt720"] .rrw-table td.rrw-c-pay::before {
	content: attr(data-label) ": "; color: var(--bo-text-2, var(--text-muted)); }
.bo-win[data-bw~="lt720"] .rrw-table td.num, .bo-win[data-bw~="lt720"] .rrw-table td.rrw-c-pay { grid-column: 1 / -1; }
.bo-win[data-bw~="lt720"] .rrw-table td.rrw-act { grid-column: 1 / -1; margin-top: 8px; display: flex; gap: 6px; }
.bo-win[data-bw~="lt720"] .rrw-table td.rrw-act .btn { flex: 1; padding: 6px 8px; }
.bo-win[data-bw~="lt720"] .rrw-table tr.late, .bo-win[data-bw~="lt720"] .rrw-table tr.soon { box-shadow: none; }
.bo-win[data-bw~="lt720"] .rrw-table tr.late { border-left: 3px solid #dc2626; }
.bo-win[data-bw~="lt720"] .rrw-table tr.soon { border-left: 3px solid #f59e0b; }
.bo-win[data-bw~="lt720"] .rrw-table tr td:first-child { box-shadow: none; }
`;

frappe.pages["regulated-reporting"].on_page_load = function (wrapper) {
	frappe.dom.set_style(RR_CSS, "regulated-reporting");
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Регламентована звітність"), single_column: true });
	const esc = frappe.utils.escape_html;
	const money = (v) => format_number(v || 0, null, 2);
	const day = (v) => (v ? frappe.datetime.str_to_user(v) : "");
	const state = { rows: [], setup: false };
	const $root = $(`<div class="rrw">
		<div class="rrw-tabs"><button type="button" data-tab="calendar" class="on">${__("Календар звітності")}</button><button type="button" data-tab="all">${__("Усі звіти (як у 1С)")}</button></div>
		<div class="rrw-bar">
			<div class="rrw-org"><label class="rrw-l">${__("Організація")}</label><div class="rrw-org-c"></div></div>
			<div class="rrw-date"><label class="rrw-l">${__("Строки подання з")}</label><div class="rrw-from"></div></div>
			<div class="rrw-date"><label class="rrw-l">${__("по")}</label><div class="rrw-to"></div></div>
			<label class="rrw-check"><input type="checkbox" class="rrw-pending"> ${__("Лише неподані")}</label>
			<div class="rrw-sp"></div>
			<button type="button" class="btn btn-default btn-sm rrw-refresh">${frappe.utils.icon("refresh-cw", "sm")} ${__("Оновити")}</button>
			<button type="button" class="btn btn-primary btn-sm rrw-fill-all">${__("Заповнити все за період")}</button>
		</div>
		<div class="rrw-setup"></div>
		<div class="rrw-kpis"></div>
		<div class="rrw-cat" style="display:none"></div>
		<div class="rrw-table-wrap"><table class="rrw-table"><thead><tr>
			<th>${__("Строк подання")}</th><th>${__("Звіт")}</th><th>${__("Період")}</th><th>${__("Стан")}</th>
			<th class="num">${__("До сплати")}</th><th class="num">${__("До повернення")}</th><th>${__("Строк сплати")}</th><th></th>
		</tr></thead><tbody></tbody></table></div>
	</div>`).appendTo(page.body);

	const control = (parent, df) =>
		frappe.ui.form.make_control({ parent: $root.find(parent), df, render_input: true });
	const org = control(".rrw-org-c", { fieldtype: "Link", options: "Organization", fieldname: "organization", change: () => load() });
	const from = control(".rrw-from", { fieldtype: "Date", fieldname: "date_from", change: () => load() });
	const to = control(".rrw-to", { fieldtype: "Date", fieldname: "date_to", change: () => load() });

	const args = () => ({ organization: org.get_value(), date_from: from.get_value(), date_to: to.get_value() });

	function draw() {
		const today = frappe.datetime.get_today();
		const rows = state.rows;
		const open = (r) => !RR_FILED.includes(r.status) && !r.before_hivefirm;
		const late = rows.filter((r) => r.days_left < 0 && open(r));
		const next = rows.find((r) => r.days_left >= 0 && open(r));
		const pay = rows.reduce((s, r) => s + (open(r) ? r.amount_to_pay || 0 : 0), 0);
		$root.find(".rrw-kpis").html(`
			<div class="rrw-kpi${late.length ? " err" : ""}"><span>${__("Прострочено")}</span><b>${late.length}</b></div>
			<div class="rrw-kpi"><span>${__("Найближчий строк")}</span><b>${next ? day(next.deadline) : "—"}</b>
				${next ? `<span>${esc(next.item)}, ${esc(next.period_label)}</span>` : ""}</div>
			<div class="rrw-kpi"><span>${__("До сплати за неподаними")}</span><b>${money(pay)}</b></div>
			<div class="rrw-kpi"><span>${__("Звітів у періоді")}</span><b>${rows.length}</b></div>`);
		$root.find(".rrw-setup").html(
			state.setup
				? `<div class="rrw-note"><div><b>${__("Налаштуйте подання звітності")}</b><br><span class="text-muted">${__(
						"Код органу ДПС, підписант і ключ КЕП — без них звіт не підписати й не надіслати"
				  )}</span></div><div class="rrw-sp"></div><button type="button" class="btn btn-default btn-sm rrw-setup-btn">${__("Налаштувати")}</button></div>`
				: ""
		);
		const $body = $root.find("tbody");
		if (!rows.length) {
			$body.html(`<tr><td colspan="8" class="rrw-empty">${__("За цей період звітів немає")}</td></tr>`);
			return;
		}
		$body.html(
			rows
				.map((r, i) => {
					const [label, tone] = RR_STATUS[r.status] || [r.status, "muted"];
					const filed = RR_FILED.includes(r.status) || !!r.before_hivefirm;
					const cls = !filed && r.days_left < 0 ? "late" : !filed && r.days_left <= 7 ? "soon" : "";
					const days = filed ? "" : r.days_left < 0 ? __("прострочено на {0} дн.", [-r.days_left]) : r.days_left === 0 ? __("сьогодні") : __("через {0} дн.", [r.days_left]);
					const action = r.status === "filed_elsewhere"
						? `<button class="btn btn-default btn-xs" data-fill="${i}">${__("Заповнити для звірки")}</button>`
						: filed
						? `<button class="btn btn-default btn-xs" data-open="${i}">${__("Відкрити")}</button>`
						: r.report
						? `<button class="btn btn-default btn-xs" data-fill="${i}">${__("Заповнити все")}</button> <button class="btn btn-default btn-xs" data-open="${i}">${__("Відкрити")}</button>`
						: `<button class="btn btn-primary btn-xs" data-fill="${i}">${__("Створити і заповнити")}</button>`;
					return `<tr class="${cls}${r.report ? " is-open" : ""}" data-i="${i}">
						<td class="rrw-c-deadline">${day(r.deadline)}<div class="rrw-days ${cls}">${esc(days)}</div></td>
						<td class="rrw-c-item">${esc(r.item)}</td><td class="rrw-c-period">${esc(r.period_label)}</td>
						<td class="rrw-c-state"><span class="rrw-chip ${tone}">${esc(__(label))}</span></td>
						<td class="num" data-label="${__("До сплати")}">${r.report ? money(r.amount_to_pay) : ""}</td>
						<td class="num" data-label="${__("До повернення")}">${r.report && r.amount_refund ? money(r.amount_refund) : ""}</td>
						<td class="rrw-c-pay" data-label="${__("Строк сплати")}">${r.report ? day(r.payment_deadline) : ""}</td>
						<td class="rrw-act">${action}</td></tr>`;
				})
				.join("")
		);
	}

	function load() {
		if (state.tab === "all") return load_catalog();
		const a = args();
		if (!a.organization || !a.date_from || !a.date_to) return;
		return frappe
			.xcall(RR + "obligations", { ...a, pending_only: $root.find(".rrw-pending").is(":checked") ? 1 : 0 })
			.then((r) => {
				state.rows = r.rows || [];
				state.setup = !!r.setup_missing;
				draw();
			});
	}

	function fill(row) {
		return frappe
			.call({
				method: RR + "create_and_fill",
				args: { organization: org.get_value(), report_kind: row.report_kind, periodicity: row.periodicity, year: row.year,
					period_number: row.period_number, report: row.report || null },
				freeze: true,
				freeze_message: __("Заповнення і перевірка: {0}, {1}", [row.item, row.period_label]),
			})
			.then((r) => {
				frappe.show_alert({ message: __("Звіт заповнено і перевірено"), indicator: "green" });
				return load().then(() => frappe.set_route("Form", "Regulated Report", r.message));
			});
	}

	$root.on("click", "[data-fill]", function (e) {
		e.stopPropagation();
		fill(state.rows[+this.dataset.fill]);
	});
	$root.on("click", "[data-open]", function (e) {
		e.stopPropagation();
		frappe.set_route("Form", "Regulated Report", state.rows[+this.dataset.open].report);
	});
	$root.on("click", "tr.is-open", function () {
		frappe.set_route("Form", "Regulated Report", state.rows[+this.dataset.i].report);
	});
	$root.on("click", ".rrw-refresh", () => load());
	$root.on("change", ".rrw-pending", () => load());
	$root.on("click", ".rrw-setup-btn", () => frappe.new_doc("Reporting Setting", { organization: org.get_value() }));
	$root.on("click", ".rrw-fill-all", () => {
		const open = state.rows.filter((r) => !RR_FILED.includes(r.status));
		if (!open.length) return frappe.show_alert({ message: __("Усі звіти періоду подано"), indicator: "green" });
		frappe.confirm(__("Створити й заповнити {0} звітів за період?", [open.length]), () =>
			frappe
				.call({ method: RR + "fill_period", args: args(), freeze: true, freeze_message: __("Заповнення звітів періоду…") })
				.then((r) => {
					const res = r.message || {};
					if ((res.failed || []).length) {
						frappe.msgprint({
							title: __("Заповнено {0}, не вдалося {1}", [res.done.length, res.failed.length]),
							message: res.failed.map((f) => `<b>${esc(f.item)}, ${esc(f.period)}</b>: ${esc(f.error)}`).join("<br>"),
							indicator: "orange",
						});
					} else {
						frappe.show_alert({ message: __("Заповнено звітів: {0}", [res.done.length]), indicator: "green" });
					}
					load();
				})
		);
	});


	// «Усі звіти (як у 1С)»: the groups and the reports of 1С, every one created and filled for any period by one click
	const PERIODS = { month: __("Місяць"), quarter: __("Квартал"), half_year: __("Півріччя"), nine_months: __("9 місяців"),
		year: __("Рік"), custom: __("Довільний період") };
	const MONTH_NAMES = ["січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень",
		"жовтень", "листопад", "грудень"];

	function set_tab(tab) {
		state.tab = tab;
		$root.find(".rrw-tabs button").each(function () { $(this).toggleClass("on", this.dataset.tab === tab); });
		const all = tab === "all";
		$root.find(".rrw-date, .rrw-check, .rrw-fill-all, .rrw-kpis, .rrw-table-wrap, .rrw-setup").toggle(!all);
		$root.find(".rrw-cat").toggle(all);
		load();
	}

	function load_catalog() {
		if (!org.get_value()) return Promise.resolve();
		return frappe.xcall(RR + "catalog", { organization: org.get_value() }).then((groups) => {
			state.catalog = groups;
			$root.find(".rrw-cat").html(groups.map((g, gi) => `<div class="rrw-grp"><h4>${esc(g.group)}</h4>${g.items.map((it, ii) => {
				const [label, tone] = it.last ? RR_STATUS[it.last.status] || [it.last.status, "muted"] : [];
				const action = it.kind
					? `<button class="btn btn-primary btn-xs" data-new="${gi}.${ii}">${__("Створити")}</button>`
					: it.route ? `<button class="btn btn-default btn-xs" data-route="${esc(it.route)}">${__("Відкрити")}</button>` : "";
				const last = it.last
					? `<span>${__("Останній")}: <a data-report="${esc(it.last.name)}">${esc(it.last.period_label)}</a></span>
					   <span class="rrw-chip ${tone}">${esc(__(label))}</span><a data-list="${esc(it.kind)}">${__("усі звіти ({0})", [it.count])}</a>`
					: it.kind ? `<span class="text-muted">${__("Звітів ще немає")}${it.periodicity ? " · " + esc(PERIODS[it.periodicity] || "") : ""}${it.recipient ? " · " + esc(it.recipient) : ""}</span>` : "";
				return `<div class="rrw-it${it.kind || it.route ? "" : " off"}"><div class="t">${esc(it.title)}</div>
					${it.note ? `<div class="n">${esc(it.note)}</div>` : ""}${last ? `<div class="l">${last}</div>` : ""}<div class="a">${action}</div></div>`;
			}).join("")}</div>`).join(""));
		});
	}

	function last_period(periodicity) {
		const d = frappe.datetime.str_to_obj(frappe.datetime.get_today());
		const m = d.getMonth() + 1, y = d.getFullYear();
		if (periodicity === "month") return m === 1 ? [y - 1, 12] : [y, m - 1];
		if (periodicity === "quarter") { const q = Math.ceil(m / 3) - 1; return q ? [y, q] : [y - 1, 4]; }
		return [y - 1, 1];
	}

	function new_report(item) {
		const periodicity = item.periodicity || "year";
		const [year, number] = last_period(periodicity);
		const numbers = periodicity === "month" ? MONTH_NAMES.map((n, i) => ({ value: String(i + 1), label: n }))
			: periodicity === "quarter" ? [1, 2, 3, 4].map((q) => ({ value: String(q), label: __("{0} квартал", [q]) })) : null;
		const vat = item.kind === "vat_return";
		const dialog = new frappe.ui.Dialog({
			title: item.title,
			fields: [
				{ fieldname: "custom_from", fieldtype: "Date", label: __("Період з"), reqd: periodicity === "custom", hidden: periodicity !== "custom",
					default: frappe.datetime.month_start() },
				{ fieldname: "custom_to", fieldtype: "Date", label: __("по"), reqd: periodicity === "custom", hidden: periodicity !== "custom",
					default: frappe.datetime.month_end() },
				{ fieldname: "year", fieldtype: "Int", label: __("Рік"), default: year, hidden: periodicity === "custom" },
				{ fieldname: "period_number", fieldtype: "Select", label: PERIODS[periodicity], options: numbers || [],
					default: String(number), hidden: !numbers },
				{ fieldname: "report_type", fieldtype: "Select", label: __("Тип звіту"), hidden: !vat && !/Уточню/.test(item.title),
					options: [{ value: "original", label: __("Звітна") }, { value: "new_original", label: __("Звітна нова") },
						{ value: "correcting", label: __("Уточнююча") }], default: /Уточню/.test(item.title) ? "correcting" : "original" },
				{ fieldname: "hint", fieldtype: "HTML", options: `<div class="text-muted small">${esc(item.note || "")}</div>` },
			],
			primary_action_label: __("Створити і заповнити"),
			primary_action(v) {
				dialog.hide();
				frappe.call({
					method: RR + "create_report",
					args: { organization: org.get_value(), report_kind: item.kind, periodicity, year: v.year, period_number: v.period_number || 1,
						period_from: v.custom_from, period_to: v.custom_to, report_type: v.report_type || "original" },
					freeze: true, freeze_message: __("Заповнення і перевірка: {0}", [item.title]),
				}).then((r) => {
					frappe.show_alert({ message: __("Звіт заповнено і перевірено"), indicator: "green" });
					frappe.set_route("Form", "Regulated Report", r.message);
				});
			},
		});
		dialog.show();
	}

	$root.on("click", ".rrw-tabs button", function () { set_tab(this.dataset.tab); });
	$root.on("click", "[data-new]", function () {
		const [g, i] = this.dataset.new.split(".").map(Number);
		new_report(state.catalog[g].items[i]);
	});
	$root.on("click", "[data-report]", function () { frappe.set_route("Form", "Regulated Report", this.dataset.report); });
	$root.on("click", "[data-list]", function () {
		frappe.set_route("List", "Regulated Report", { organization: org.get_value(), report_kind: this.dataset.list });
	});
	$root.on("click", "[data-route]", function () {
		const route = this.dataset.route;
		frappe.set_route(...(route.includes("/") ? route.split("/") : [route]));
	});

	frappe.xcall(RR + "defaults").then((d) => {
		org.set_value(d.organization);
		from.set_value(d.date_from);
		to.set_value(d.date_to);
		setTimeout(load, 50);
	});
};
