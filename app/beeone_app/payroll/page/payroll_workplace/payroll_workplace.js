// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Зарплата» (user 2026-11-24: «зручніше і крутіше ніж в 1С»): the year as a strip of months, the month on one screen —
// the state, «Розрахувати зарплату» in one click, the checks before posting, every employee with the change against the
// previous month, the explanation of every number, «Провести і створити відомості», the budget dates.
// docs/зарплата/робоче-місце-зарплата.md
const PW = "beeone_app.payroll.page.payroll_workplace.payroll_workplace.";
const PW_STATE = { none: ["не розраховано", "muted"], draft: ["розраховано, не проведено", "warn"], posted: ["проведено, до виплати", "info"],
	paid: ["виплачено", "ok"] };
const PW_CSS = `
.pw { display: flex; flex-direction: column; gap: 12px; }
.pw-bar { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; }
.pw-bar .frappe-control, .pw-bar .form-group { margin: 0; } .pw-bar .control-label, .pw-bar .help-box { display: none !important; }
.pw-bar .pw-org { width: 280px; } .pw-l { display: block; font-size: 11px; color: var(--bo-text-2, var(--text-muted)); margin: 0 0 3px; }
.pw-year { display: inline-flex; align-items: center; height: 32px; border: 1px solid var(--bo-border, var(--border-color)); border-radius: 8px; background: var(--bo-surface, var(--card-bg)); }
.pw-year button { border: 0; background: none; width: 30px; height: 30px; } .pw-year b { min-width: 52px; text-align: center; }
.pw-months { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 6px; }
.pw-m { border: 1px solid var(--bo-border, var(--border-color)); border-radius: 9px; padding: 6px 8px; cursor: pointer; background: var(--bo-surface, var(--card-bg)); min-width: 0; }
.pw-m:hover { border-color: var(--bf-accent, #2563eb); }
.pw-m.on { border-color: var(--bf-accent, #2563eb); box-shadow: 0 0 0 2px color-mix(in srgb, var(--bf-accent, #2563eb) 25%, transparent); }
.pw-m .n { font-size: 12px; font-weight: 600; text-transform: capitalize; } .pw-m .v { font-size: 11px; color: var(--bo-text-2, var(--text-muted)); font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pw-m .d { height: 4px; border-radius: 2px; margin-top: 5px; background: #e2e8f0; }
.pw-m.s-draft .d { background: #f59e0b; } .pw-m.s-posted .d { background: #3b82f6; } .pw-m.s-paid .d { background: #16a34a; }
.pw-hero { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 12px; align-items: center; border: 1px solid var(--bo-border, var(--border-color));
	border-radius: 12px; padding: 14px 16px; background: var(--bo-surface, var(--card-bg)); }
.pw-hero h2 { margin: 0; font-size: 20px; text-transform: capitalize; } .pw-steps { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }
.pw-step { font-size: 12px; padding: 2px 10px; border-radius: 999px; background: color-mix(in srgb, #64748b 12%, transparent); color: var(--bo-text-2, var(--text-muted)); }
.pw-step.done { background: color-mix(in srgb, #16a34a 15%, transparent); color: #15803d; } .pw-step.now { background: color-mix(in srgb, var(--bf-accent, #2563eb) 15%, transparent); color: var(--bf-accent, #2563eb); font-weight: 600; }
.pw-act { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; } .pw-act .btn-lg { font-size: 15px; padding: 9px 18px; } .pw-adv { align-self: center; color: #475569; font-size: 13px; margin-right: 6px; }
.pw-kpis { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; }
.pw-kpi { border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px; padding: 9px 12px; background: var(--bo-surface, var(--card-bg)); min-width: 0; }
.pw-kpi span { display: block; font-size: 11px; color: var(--bo-text-2, var(--text-muted)); } .pw-kpi b { font-size: 17px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.pw-kpi small { display: block; font-size: 11px; color: var(--bo-text-2, var(--text-muted)); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.pw-main { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 12px; align-items: start; }
.pw-card { border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px; background: var(--bo-surface, var(--card-bg)); overflow: hidden; }
.pw-card h4 { margin: 0; padding: 9px 12px; font-size: 13px; border-bottom: 1px solid var(--bo-border, var(--border-color)); display: flex; gap: 8px; align-items: center; }
.pw-t { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
.pw-t th { text-align: right; font-weight: 500; font-size: 11.5px; color: var(--bo-text-2, var(--text-muted)); padding: 7px 8px; border-bottom: 1px solid var(--bo-border, var(--border-color)); white-space: nowrap; }
.pw-t td { padding: 7px 8px; border-bottom: 1px solid var(--bo-row-line, #f1f5f9); text-align: right; white-space: nowrap; }
.pw-t .l { text-align: left; } .pw-t tr.r { cursor: pointer; } .pw-t tr.r:hover td { background: var(--bo-surface-2, #f4f6fa); }
.pw-t tr.on td { background: color-mix(in srgb, var(--bf-accent, #2563eb) 9%, transparent); } .pw-t tr.tot td { font-weight: 600; border-top: 1px solid var(--bo-border, var(--border-color)); }
.pw-t td.name { white-space: normal; } .pw-t td.name small { display: block; color: var(--bo-text-2, var(--text-muted)); font-size: 11px; }
.pw-z { color: var(--bo-text-3, #94a3b8); } .pw-up { color: #15803d; font-size: 11px; } .pw-dn { color: #dc2626; font-size: 11px; }
.pw-f { display: inline-block; font-size: 10.5px; border-radius: 6px; padding: 0 6px; margin: 2px 4px 0 0; white-space: nowrap; }
.pw-f.info { background: color-mix(in srgb, #3b82f6 14%, transparent); color: #1d4ed8; } .pw-f.warn { background: color-mix(in srgb, #f59e0b 18%, transparent); color: #b45309; }
.pw-f.err { background: color-mix(in srgb, #dc2626 14%, transparent); color: #dc2626; }
.pw-side { display: flex; flex-direction: column; gap: 12px; }
.pw-list { padding: 4px 12px 10px; font-size: 12.5px; } .pw-list div { align-items: flex-start; padding: 5px 0; border-bottom: 1px dashed var(--bo-row-line, #e2e8f0); display: flex; gap: 8px; justify-content: space-between; }
.pw-list div:last-child { border: 0; } .pw-list a { cursor: pointer; }
.pw-ok { padding: 14px 12px; color: #15803d; font-size: 13px; }
.pw-x { padding: 10px 12px; font-size: 12.5px; } .pw-x .ln { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2px 10px; padding: 6px 0; border-bottom: 1px dashed var(--bo-row-line, #e2e8f0); }
.pw-x .ln small { grid-column: 1 / -1; color: var(--bo-text-2, var(--text-muted)); font-size: 11.5px; } .pw-x h5 { margin: 10px 0 2px; font-size: 11px; text-transform: uppercase; color: var(--bo-text-2, var(--text-muted)); letter-spacing: .04em; }
.pw-spark { display: flex; gap: 4px; align-items: flex-end; height: 56px; margin-top: 6px; } .pw-spark div { flex: 1; background: color-mix(in srgb, var(--bf-accent, #2563eb) 30%, transparent); border-radius: 3px 3px 0 0; position: relative; min-height: 2px; }
.pw-spark div.cur { background: var(--bf-accent, #2563eb); } .pw-spark-l { display: flex; gap: 4px; font-size: 10px; color: var(--bo-text-2, var(--text-muted)); } .pw-spark-l span { flex: 1; text-align: center; }
.pw-note { padding: 10px 14px; border-radius: 10px; border: 1px solid color-mix(in srgb, #f59e0b 45%, transparent); background: color-mix(in srgb, #f59e0b 10%, transparent); font-size: 13px; }
.bo-win[data-bw~="lt1440"] .pw-kpis { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.bo-win[data-bw~="lt1024"] .pw-main { grid-template-columns: minmax(0, 1fr); } .bo-win[data-bw~="lt1024"] .pw-months { grid-template-columns: repeat(6, minmax(0, 1fr)); }
.bo-win[data-bw~="lt720"] .pw-kpis { grid-template-columns: 1fr 1fr; } .bo-win[data-bw~="lt720"] .pw-hero { grid-template-columns: 1fr; }
.bo-win[data-bw~="lt720"] .pw-act { justify-content: stretch; } .bo-win[data-bw~="lt720"] .pw-act .btn { flex: 1; }
.bo-win[data-bw~="lt720"] .pw-bar .pw-org { width: 100%; } .bo-win[data-bw~="lt720"] .pw-t .c-x { display: none; }
`;

frappe.pages["payroll-workplace"].on_page_load = function (wrapper) {
	frappe.dom.set_style(PW_CSS, "payroll-workplace");
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Зарплата"), single_column: true });
	const esc = frappe.utils.escape_html;
	const money = (v) => (v ? format_number(v, null, 2) : '<span class="pw-z">—</span>');
	const state = { year: new Date().getFullYear(), period: null, data: null, selected: null };
	const $root = $(`<div class="pw">
		<div class="pw-bar"><div class="pw-org"><label class="pw-l">${__("Організація")}</label><div class="pw-org-c"></div></div>
			<div><label class="pw-l">${__("Рік")}</label><div class="pw-year"><button type="button" data-y="-1">‹</button><b></b><button type="button" data-y="1">›</button></div></div></div>
		<div class="pw-months"></div>
		<div class="pw-body"></div>
	</div>`).appendTo(page.body);
	const org = frappe.ui.form.make_control({ parent: $root.find(".pw-org-c"), render_input: true,
		df: { fieldtype: "Link", options: "Organization", fieldname: "organization", change: () => load_year() } });

	function load_year() {
		if (!org.get_value()) return;
		$root.find(".pw-year b").text(state.year);
		return frappe.xcall(PW + "year", { organization: org.get_value(), year: state.year }).then((months) => {
			$root.find(".pw-months").html(months.map((m) => `<div class="pw-m s-${m.state}${m.period === state.period ? " on" : ""}" data-p="${m.period}"
				title="${esc(__(PW_STATE[m.state][0]))}"><div class="n">${esc(m.label)}</div><div class="v">${m.accrued ? format_number(m.accrued, null, 0) : "—"}</div><div class="d"></div></div>`).join(""));
			if (!state.period || state.period.slice(0, 4) !== String(state.year)) {
				// the current month of the year, else the last one that has the payroll
				const today = frappe.datetime.get_today().slice(0, 7) + "-01";
				const here = months.find((m) => m.period === today);
				state.period = (here || [...months].reverse().find((m) => m.state !== "none") || months[0]).period;
				$root.find(`.pw-m[data-p="${state.period}"]`).addClass("on");
			}
			load_month();
		});
	}

	function load_month() {
		return frappe.xcall(PW + "month", { organization: org.get_value(), period: state.period }).then((d) => {
			state.data = d;
			draw();
			if (state.selected && d.rows.some((r) => r.employee === state.selected)) explain(state.selected);
		});
	}

	function draw() {
		const d = state.data, t = d.totals;
		const main = d.main, posted = d.posted;
		// a step is done for the whole team only: an employee without the accrual keeps the month at «Розраховано»
		const missing = d.rows.filter((r) => !r.accrued).length;
		const calculated = d.docs.length > 0 && !missing;
		const allPosted = calculated && d.docs.every((x) => x.docstatus === 1);
		const paid = allPosted && t.net > 0 && t.debt <= 0.01 && t.paid >= t.net - 0.01;
		const steps = [
			[missing && d.docs.length ? __("Розраховано: не всім ({0})", [missing]) : __("Розраховано"), calculated], [__("Проведено"), allPosted],
			[__("Відомості"), allPosted && d.statements.length > 0], [__("Виплачено"), paid],
		];
		const now = steps.findIndex((s) => !s[1]);
		let actions = "";
		if (d.blocked) actions = `<button class="btn btn-default pw-docs">${__("Документи місяця")}</button>`;
		else if (!main) actions = `<button class="btn btn-primary btn-lg pw-calc">${__("Розрахувати зарплату")}</button>`;
		else if (!posted) actions = `<button class="btn btn-default pw-calc">${__("Перерахувати")}</button><button class="btn btn-primary btn-lg pw-post">${__("Провести і створити відомості")}</button>`;
		else actions = `<button class="btn btn-default pw-calc">${__("Перерахувати")}</button>` + (d.statements.length ? `<button class="btn btn-primary pw-st">${__("Відомості на виплату")}</button>` : `<button class="btn btn-primary btn-lg pw-post">${__("Створити відомості")}</button>`);
		// T-2592: the payslips of a posted month go to the employees by e-mail; the journal shows to whom, when, the error
		if (posted) actions += `<button class="btn btn-default pw-slips">${__("Розрахункові листки")}</button>`;
		// the advance of the first half of the month: its own document and statements, before the salary of the month
		const adv = d.advance;
		const advDone = adv && adv.statements.some((x) => x.state !== "draft");
		const advance = d.blocked ? "" : adv
			? `<div class="pw-adv">${__("Аванс")}: <a data-doc="Payroll Advance|${esc(adv.name)}">${money(adv.total)}</a>`
				+ adv.statements.map((x) => ` · <a data-doc="Payroll Statement|${esc(x.name)}">${esc(x.name)}</a>`).join("")
				+ (advDone ? "" : ` <button class="btn btn-xs btn-default pw-adv-calc">${__("Перерахувати аванс")}</button>`) + `</div>`
			: (!posted ? `<button class="btn btn-default pw-adv-calc">${__("Розрахувати аванс")}</button>` : "");
		actions = advance + actions;
		const change = t.prev_accrued ? (t.accrued / t.prev_accrued - 1) * 100 : null;
		const cls = (r) => (r.flags.some((f) => f.level === "err") ? "err" : r.flags.some((f) => f.level === "warn") ? "warn" : "");
		$root.find(".pw-body").html(`
			<div class="pw-hero"><div><h2>${esc(d.label)}</h2>
				<div class="pw-steps">${steps.map((s, i) => `<span class="pw-step ${s[1] ? "done" : i === now ? "now" : ""}">${s[1] ? "✓ " : ""}${s[0]}</span>`).join("")}</div>
				${d.blocked ? `<div class="pw-note" style="margin-top:10px">${esc(d.blocked)}</div>` : ""}</div>
				<div class="pw-act">${actions}</div></div>
			<div class="pw-kpis">
				<div class="pw-kpi"><span>${__("Нараховано (ФОП)")}</span><b>${money(t.accrued)}</b><small>${change === null ? "&nbsp;" : `${change >= 0 ? "▲" : "▼"} ${Math.abs(change).toFixed(1)} % ${__("до минулого місяця")}`}</small></div>
				<div class="pw-kpi"><span>${__("Утримано ПДФО + ВЗ")}</span><b>${money(t.pit + t.military_levy)}</b><small>${__("ПДФО")} ${format_number(t.pit, null, 2)} · ${__("ВЗ")} ${format_number(t.military_levy, null, 2)}</small></div>
				<div class="pw-kpi"><span>${__("ЄСВ роботодавця")}</span><b>${money(t.ssc)}</b><small>${__("до сплати")} ${esc(d.dates[1].when)}</small></div>
				<div class="pw-kpi"><span>${__("Вартість для компанії")}</span><b>${money(t.cost)}</b><small>${__("ФОП + ЄСВ")}</small></div>
				<div class="pw-kpi"><span>${__("До виплати на руки")}</span><b>${money(t.net)}</b><small>${__("виплачено")} ${format_number(t.paid, null, 2)}</small></div>
				<div class="pw-kpi"><span>${__("Борг з виплати")}</span><b style="${t.debt > 0.01 ? "color:#dc2626" : ""}">${money(t.debt)}</b><small>${d.rows.length} ${__("працівн.")}</small></div>
			</div>
			<div class="pw-main">
				<div class="pw-card"><h4>${__("Працівники")}</h4><div style="overflow:auto"><table class="pw-t"><thead><tr>
					<th class="l">${__("Працівник")}</th><th>${__("Нараховано")}</th><th class="c-x">${__("ПДФО")}</th><th class="c-x">${__("ВЗ")}</th>
					<th class="c-x">${__("ЄСВ")}</th><th>${__("На руки")}</th><th class="c-x">${__("Виплачено")}</th><th>${__("Борг")}</th></tr></thead><tbody>
					${d.rows.map((r) => {
						const delta = r.prev_accrued && r.accrued ? (r.accrued / r.prev_accrued - 1) * 100 : null;
						return `<tr class="r ${r.employee === state.selected ? "on" : ""}" data-e="${esc(r.employee)}"><td class="l name">${esc(r.title.replace(/\s*\(\d+\)$/, ""))}
							<small>${esc(r.position || "")}${r.payout_method === "cash" ? " · " + __("готівка") : ""}</small>
							${r.flags.map((f) => `<span class="pw-f ${f.level}">${esc(f.text)}</span>`).join("")}</td>
							<td>${money(r.accrued)}${delta !== null && Math.abs(delta) >= 0.5 ? `<br><span class="${delta > 0 ? "pw-up" : "pw-dn"}">${delta > 0 ? "▲" : "▼"} ${Math.abs(delta).toFixed(0)} %</span>` : ""}</td>
							<td class="c-x">${money(r.pit)}</td><td class="c-x">${money(r.military_levy)}</td><td class="c-x">${money(r.ssc)}</td>
							<td><b>${money(r.net)}</b></td><td class="c-x">${money(r.paid)}</td><td>${r.debt > 0.01 ? `<span style="color:#dc2626">${format_number(r.debt, null, 2)}</span>` : money(0)}</td></tr>`;
					}).join("")}
					<tr class="tot"><td class="l">${__("Разом")}</td><td>${money(t.accrued)}</td><td class="c-x">${money(t.pit)}</td><td class="c-x">${money(t.military_levy)}</td>
						<td class="c-x">${money(t.ssc)}</td><td>${money(t.net)}</td><td class="c-x">${money(t.paid)}</td><td>${money(t.debt)}</td></tr>
					</tbody></table></div></div>
				<div class="pw-side">
					<div class="pw-card pw-explain" style="${state.selected ? "" : "display:none"}"></div>
					<div class="pw-card"><h4>${__("Перевірте перед проведенням")} ${d.checks.length ? `<span class="pw-f warn">${group_checks(d.checks).length}</span>` : ""}</h4>
						${d.checks.length ? `<div class="pw-list">${group_checks(d.checks).map((c) => `<div><a data-e="${esc(c.employee)}">${esc(c.title.replace(/\s*\(\d+\)$/, ""))}</a><span>${c.items.map((i) => `<span class="pw-f ${i.level}">${esc(i.text)}</span>`).join("")}</span></div>`).join("")}</div>`
							: `<div class="pw-ok">✓ ${__("Усе гаразд")}</div>`}</div>
					<div class="pw-card"><h4>${__("Строки сплати й звітності")}</h4><div class="pw-list">${d.dates.map((x) => `<div><span>${esc(x.what)}</span><b>${esc(x.when)}</b></div>`).join("")}</div></div>
					<div class="pw-card"><h4>${__("Документи місяця")}</h4><div class="pw-list">
						${d.docs.map((x) => `<div><a data-doc="Payroll Accrual|${esc(x.name)}">${__("Нарахування")} ${esc(x.name)}</a><span>${x.docstatus === 1 ? __("проведено") : __("чернетка")} · ${format_number(x.total_accrued, null, 2)}</span></div>`).join("")}
						${d.statements.map((x) => `<div><a data-doc="Payroll Statement|${esc(x.name)}">${__("Відомість")} ${esc(x.name)}</a><span>${x.payout_method === "cash" ? __("готівка") : __("картка")} · ${format_number(x.total_amount, null, 2)}</span></div>`).join("")}
						${!d.docs.length && !d.statements.length ? `<div><span class="pw-z">${__("Документів ще немає")}</span></div>` : ""}</div></div>
				</div>
			</div>`);
	}

	function group_checks(checks) {
		const by = {};
		checks.forEach((c) => { (by[c.employee] = by[c.employee] || { employee: c.employee, title: c.title, items: [] }).items.push(c); });
		return Object.values(by);
	}

	function explain(employee) {
		state.selected = employee;
		$root.find(".pw-t tr.r").removeClass("on").filter(`[data-e="${CSS.escape(employee)}"]`).addClass("on");
		frappe.xcall(PW + "employee", { organization: org.get_value(), period: state.period, employee }).then((x) => {
			const group = (kind, title) => {
				const lines = x.lines.filter((l) => l.kind === kind);
				return lines.length ? `<h5>${title}</h5>` + lines.map((l) => `<div class="ln"><span>${esc(l.title)}</span><b>${format_number(l.amount, null, 2)}</b><small>${esc(l.how)}</small></div>`).join("") : "";
			};
			const top = Math.max(...x.history.map((h) => h.accrued), 1);
			$root.find(".pw-explain").show().html(`<h4>${esc((x.title || "").replace(/\s*\(\d+\)$/, ""))}<a class="pw-close" style="margin-left:auto;cursor:pointer">✕</a></h4><div class="pw-x">
				${group("accrual", __("Нараховано"))}${group("deduction", __("Утримано"))}${group("contribution", __("ЄСВ роботодавця"))}
				${!x.lines.length ? `<div class="pw-z">${__("У цьому місяці нічого не нараховано")}</div>` : ""}
				<h5>${__("Виплата")}</h5><div class="ln"><span>${__("Виплачено")}</span><b>${format_number(x.paid, null, 2)}</b></div>
				<div class="ln"><span>${__("Борг")}</span><b>${format_number(x.debt, null, 2)}</b></div>
				<h5>${__("Нараховано за пів року")}</h5>
				<div class="pw-spark">${x.history.map((h, i) => `<div class="${i === x.history.length - 1 ? "cur" : ""}" style="height:${Math.round((h.accrued / top) * 100)}%" title="${esc(h.label)}: ${format_number(h.accrued, null, 2)}"></div>`).join("")}</div>
				<div class="pw-spark-l">${x.history.map((h) => `<span>${esc(h.label)}</span>`).join("")}</div></div>`);
		});
	}

	function run(method, message) {
		return frappe.call({ method: PW + method, args: { organization: org.get_value(), period: state.period }, freeze: true, freeze_message: message })
			.then((r) => { load_year(); return r.message; });
	}

	$root.on("click", ".pw-year button", function () { state.year += +this.dataset.y; state.period = null; load_year(); });
	$root.on("click", ".pw-m", function () { state.period = this.dataset.p; $root.find(".pw-m").removeClass("on"); $(this).addClass("on"); load_month(); });
	$root.on("click", ".pw-t tr.r, .pw-list a[data-e]", function () { explain(this.dataset.e); });
	$root.on("click", ".pw-close", () => { state.selected = null; $root.find(".pw-explain").hide(); $root.find(".pw-t tr.r").removeClass("on"); });
	$root.on("click", "a[data-doc]", function () { const [dt, n] = this.dataset.doc.split("|"); frappe.set_route("Form", dt, n); });
	$root.on("click", ".pw-docs", () => frappe.set_route("List", "Payroll Accrual", { organization: org.get_value() }));
	$root.on("click", ".pw-st", () => frappe.set_route("List", "Payroll Statement", { organization: org.get_value(), pay_period: state.period }));
	$root.on("click", ".pw-calc", () => {
		const go = () => run("calculate", __("Розрахунок зарплати…")).then((r) => {
			(r.warnings || []).forEach((w) => frappe.show_alert({ message: w, indicator: "orange" }, 7));
			frappe.show_alert({ message: __("Зарплату розраховано"), indicator: "green" });
		});
		if (state.data.posted) frappe.confirm(__("Нарахування місяця проведено. Скасувати проведення і перерахувати?"), go);
		else go();
	});
	$root.on("click", ".pw-adv-calc", () => {
		frappe.confirm(__("Розрахувати аванс за першу половину місяця (до 15-го) і створити відомості на виплату?"), () =>
			run("advance", __("Розрахунок авансу…")).then((r) => frappe.show_alert({
				message: __("Аванс {0}: до виплати {1}; відомостей: {2}", [r.name, format_currency(r.total), r.statements.length]), indicator: "green" })));
	});
	$root.on("click", ".pw-post", () => {
		const errors = state.data.checks.filter((c) => c.level === "err").length;
		const ask = errors ? __("Є {0} помилок у перевірках. Усе одно провести і створити відомості?", [errors]) : __("Провести нарахування і створити відомості на виплату?");
		frappe.confirm(ask, () => run("post", __("Проведення…")).then((r) => frappe.show_alert({ message: __("Проведено; відомостей: {0}", [r.statements.length]), indicator: "green" })));
	});

	$root.on("click", ".pw-slips", () => payslips_dialog(org.get_value(), state.period, state.data.label));

	frappe.xcall(PW + "defaults").then((d) => { org.set_value(d.organization); state.period = d.period; state.year = +d.period.slice(0, 4); setTimeout(load_year, 50); });
};

// T-2592 «Надіслати розрахункові листки»: every employee of the month with an e-mail gets the own PDF through the mail of
// the site; the employees without an e-mail are listed; the journal of the sendings with the resending to one employee.
// Used by the workplace «Зарплата» and the posted «Нарахування зарплати».
const PSM = "beeone_app.payroll.payslip_mailing.";
const PSM_STATUS = { queued: ["у черзі", "orange"], sent: ["надіслано", "green"], error: ["помилка", "red"] };

function payslips_report(r) {
	const esc = frappe.utils.escape_html;
	const parts = [r.background
		? __("Листків у роботі: {0}. Їх буде поставлено в чергу пошти у фоні; стан — у журналі.", [r.background])
		: __("Поставлено в чергу пошти: {0}", [r.sent])];
	if (r.errors.length) parts.push(`<b>${__("Помилки")}:</b><br>` + r.errors.map((e) => `${esc(e.title || e.employee)}: ${esc(e.error || "")}`).join("<br>"));
	if (r.without_email.length) parts.push(`<b>${__("Без електронної пошти (не надіслано)")}:</b><br>` + r.without_email.map((e) => esc(e.title)).join("<br>"));
	frappe.msgprint({ title: __("Розрахункові листки"), message: parts.join("<br><br>"), indicator: r.errors.length ? "orange" : "green" });
}

function payslips_send(args) {
	return frappe.call({ method: PSM + "send_payslips", args, freeze: true, freeze_message: __("Надсилання розрахункових листків…") })
		.then((r) => { payslips_report(r.message); return r.message; });
}

function payslips_dialog(organization, period, label) {
	const esc = frappe.utils.escape_html;
	const d = new frappe.ui.Dialog({ title: __("Розрахункові листки") + (label ? " — " + label : ""), size: "large",
		fields: [{ fieldtype: "HTML", fieldname: "body" }],
		primary_action_label: __("Надіслати розрахункові листки"),
		primary_action() {
			frappe.confirm(__("Надіслати кожному працівнику з електронною поштою його розрахунковий листок за місяць?"), () =>
				payslips_send({ organization, period }).then(load));
		} });
	function load() {
		return frappe.xcall(PSM + "journal", { organization, period }).then((j) => {
			if (!j.can_send) d.get_primary_btn().hide();
			const st = (s) => `<span class="indicator-pill ${PSM_STATUS[s][1]}">${__(PSM_STATUS[s][0])}</span>`;
			d.fields_dict.body.$wrapper.html(`
				${j.without_email.length ? `<div class="pw-note" style="margin-bottom:10px"><b>${__("Без електронної пошти — листок не надсилається")} (${j.without_email.length}):</b>
					${j.without_email.map((e) => `<a data-emp="${esc(e.employee)}">${esc(e.title)}</a>`).join(", ")}</div>` : ""}
				<h5>${__("Журнал надсилання")}</h5>
				${j.rows.length ? `<table class="table table-sm"><thead><tr><th>${__("Працівник")}</th><th>${__("Email")}</th><th>${__("Коли")}</th>
					<th>${__("Хто")}</th><th>${__("Стан")}</th><th>${__("Помилка")}</th><th></th></tr></thead><tbody>
					${j.rows.map((r) => `<tr><td>${esc(r.title)}</td><td>${esc(r.email || "")}</td><td>${esc(frappe.datetime.str_to_user(r.sent_on))}</td>
						<td>${esc(r.sent_by || "")}</td><td>${st(r.status)}</td><td style="white-space:normal">${esc(r.error || "")}</td>
						<td>${j.can_send ? `<button class="btn btn-xs btn-default" data-resend="${esc(r.employee)}">${__("Надіслати повторно")}</button>` : ""}</td></tr>`).join("")}
					</tbody></table>` : `<div class="text-muted">${__("Листки за цей місяць ще не надсилалися")}</div>`}`);
		});
	}
	d.fields_dict.body.$wrapper.on("click", "[data-resend]", function () {
		payslips_send({ organization, period, employees: [this.dataset.resend] }).then(load);
	});
	d.fields_dict.body.$wrapper.on("click", "a[data-emp]", function () { frappe.set_route("Form", "Employee", this.dataset.emp); });
	d.show();
	load();
}
