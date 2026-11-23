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

	frappe.xcall(RR + "defaults").then((d) => {
		org.set_value(d.organization);
		from.set_value(d.date_from);
		to.set_value(d.date_to);
		setTimeout(load, 50);
	});
};
