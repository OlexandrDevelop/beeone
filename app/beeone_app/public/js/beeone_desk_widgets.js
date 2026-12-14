// Desktop widgets of the manager (T-2762, docs/platform/SHELL.md §6.3.2): the render functions of the own widget types of
// beeone_app. The shell calls fn(el, data, widget) and puts el.innerHTML into the card, so the output is static HTML and
// SVG (no library, no listeners; a hover hint is a <title>). Every colour is a class of beeone_desk_widgets.css that takes
// the theme variables (--bo-accent*, --bo-success*, --bo-warning*, --bo-danger*): a client with another accent gets its
// own colours, the dark theme its own.
(function () {
	frappe.provide("beeone.desk_widgets");
	const W = beeone.desk_widgets;
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const icon = (n) => (beeone.ui && beeone.ui.icon ? beeone.ui.icon(n, "bo-i-sm") : "");
	// the currency of the amounts: the accounting currency the server sends with the data of the widget
	let currency = "";
	const cur = () => {
		const c = currency || (frappe.boot.sysdefaults && frappe.boot.sysdefaults.currency);
		return c ? get_currency_symbol(c) || c : "";
	};
	const fmt = (v, digits) => format_number(v || 0, null, digits);

	// 8 400 000 -> "8,40 млн грн", 420 000 -> "420 тис. грн"
	function money(v, no_cur) {
		const a = Math.abs(v || 0);
		let out;
		if (a >= 1e6) out = `${fmt(v / 1e6, 2)} ${__("mln")}`;
		else if (a >= 1e3) out = `${fmt(v / 1e3, a >= 1e4 ? 0 : 1)} ${__("thousand")}`;
		else out = fmt(v, Number.isInteger(v || 0) ? 0 : 2);
		return no_cur || !cur() ? out : `${out} ${cur()}`;
	}
	// axis labels: 1,2 млн / 350 тис. / 900
	function tick(v) {
		const a = Math.abs(v);
		if (a >= 1e6) return `${fmt(v / 1e6, a >= 1e7 ? 0 : 1)} ${__("mln")}`;
		if (a >= 1e3) return `${fmt(v / 1e3, 0)} ${__("thousand")}`;
		return fmt(v, 0);
	}
	const pct = (v) => (v == null ? "—" : `${fmt(v, Math.abs(v) >= 100 ? 0 : 1)}%`);
	const date_obj = (s) => frappe.datetime.str_to_obj(s);
	const day_label = (s, opts) => new Intl.DateTimeFormat(frappe.boot.lang || "uk", opts).format(date_obj(s)).replace(".", "");
	const open_attr = (target) => (target ? ` data-open="${esc(JSON.stringify(target))}"` : "");
	const period_label = (p) => ({ day: __("Today"), month: __("This month"), quarter: __("This quarter"), year: __("This year") })[p] || "";
	const size_of = (w) => (w && w.size) || "l";

	function nice(v) {
		if (v <= 0) return 1;
		const p = Math.pow(10, Math.floor(Math.log10(v)));
		return [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((k) => v / p <= k + 1e-9) * p;
	}

	// a donut: parts [{label, value}] in the shades of the accent, the total in the middle
	function donut(parts, total, size, center) {
		const r = size / 2 - 9, c = 2 * Math.PI * r;
		let at = 0;
		const sum = parts.reduce((a, p) => a + Math.max(0, p.value), 0) || 1;
		const arcs = parts
			.map((p, i) => {
				const len = (Math.max(0, p.value) / sum) * c;
				const arc = `<circle class="bo-dw-arc bo-dw-c${p.other ? "o" : (i % 5) + 1}" r="${r}" cx="${size / 2}" cy="${size / 2}" stroke-dasharray="${Math.max(0, len - (parts.length > 1 ? 1.5 : 0))} ${c}" stroke-dashoffset="${-at}"><title>${esc(p.label)}: ${esc(money(p.value))}</title></circle>`;
				at += len;
				return arc;
			})
			.join("");
		return (
			`<div class="bo-dw-donut" style="width:${size}px;height:${size}px"><svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" aria-hidden="true">` +
			`<circle class="bo-dw-track" r="${r}" cx="${size / 2}" cy="${size / 2}"/><g transform="rotate(-90 ${size / 2} ${size / 2})">${arcs}</g></svg>` +
			`<div class="bo-dw-donut-c">${center != null ? center : esc(money(total, true))}</div></div>`
		);
	}

	function legend(parts, total) {
		return `<ul class="bo-dw-legend">${parts
			.map(
				(p, i) =>
					`<li><i class="bo-dw-c${p.other ? "o" : (i % 5) + 1}"></i><span class="bo-dw-legend-l" title="${esc(p.label)}">${esc(p.label)}</span>` +
					`<span class="bo-dw-legend-v"><b>${esc(money(p.value))}</b> <span class="bo-dw-muted">(${esc(pct(p.share != null ? p.share : total ? (p.value / total) * 100 : null))})</span></span></li>`
			)
			.join("")}</ul>`;
	}

	// a ring of one percent (the fulfilment of a plan)
	function ring(percent, size, tone) {
		const r = size / 2 - 10, c = 2 * Math.PI * r;
		const len = Math.max(0, Math.min(100, percent || 0)) / 100 * c;
		return (
			`<div class="bo-dw-donut" style="width:${size}px;height:${size}px"><svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}" aria-hidden="true">` +
			`<circle class="bo-dw-track is-ring" r="${r}" cx="${size / 2}" cy="${size / 2}"/>` +
			`<circle class="bo-dw-arc is-ring bo-dw-c1" r="${r}" cx="${size / 2}" cy="${size / 2}" stroke-dasharray="${len} ${c}" transform="rotate(-90 ${size / 2} ${size / 2})"/></svg>` +
			`<div class="bo-dw-donut-c is-big${tone ? " is-" + tone : ""}">${esc(pct(percent))}</div></div>`
		);
	}

	function stat(label, value, extra, cls) {
		return `<div class="bo-dw-stat${cls ? " " + cls : ""}"><span class="bo-dw-stat-l">${esc(label)}</span><b>${esc(value)}</b>${extra ? `<small>${esc(extra)}</small>` : ""}</div>`;
	}

	// ------------------------------------------------------------------ sales

	W.sales_kpi = function (el, d, w) {
		currency = d.currency || "";
		const tile = (ic, label, value) => `<div class="bo-dw-kpi">${icon(ic)}<div><span>${esc(label)}</span><b>${esc(money(value))}</b></div></div>`;
		const one = (p, label_rev, label_gp) => tile("cart", label_rev, d[p].revenue) + tile("wallet", label_gp, d[p].gross_profit);
		el.innerHTML =
			size_of(w) === "m"
				? `<div class="bo-dw-kpis is-2">${d.period === "day" ? one("day", __("Turnover for the day"), __("Gross profit for the day")) : one("month", __("Turnover for the month"), __("Gross profit for the month"))}</div>`
				: `<div class="bo-dw-kpis">${one("month", __("Turnover for the month"), __("Gross profit for the month"))}${one("day", __("Turnover for the day"), __("Gross profit for the day"))}</div>`;
	};

	W.sales_dynamics = function (el, d, w) {
		currency = d.currency || "";
		const big = size_of(w) === "xl";
		const Wd = big ? 700 : 330, H = big ? 290 : 150;
		const pad = { l: big ? 52 : 40, r: big ? 46 : 36, t: 10, b: 20 };
		const n = d.days.length, iw = Wd - pad.l - pad.r, ih = H - pad.t - pad.b;
		const rmax = nice(Math.max(0, ...d.revenue.map((v) => v || 0)));
		const pvals = d.profit.filter((v) => v != null);
		const pmax = nice(Math.max(0, ...pvals)), pmin = Math.min(0, ...pvals) < 0 ? -nice(-Math.min(...pvals)) : 0;
		const step = iw / n, bw = Math.max(2, Math.min(18, step * 0.66));
		const yr = (v) => pad.t + ih - (v / rmax) * ih;
		const yp = (v) => pad.t + ih - ((v - pmin) / (pmax - pmin || 1)) * ih;
		const x = (i) => pad.l + step * i + step / 2;
		let svg = `<svg class="bo-dw-svg" viewBox="0 0 ${Wd} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${esc(__("Sales and profit dynamics"))}"><g class="bo-dw-grid">`;
		for (let k = 0; k <= 4; k++) {
			const yy = Math.round(pad.t + ih - (ih * k) / 4) + 0.5;
			svg += `<line x1="${pad.l}" x2="${Wd - pad.r}" y1="${yy}" y2="${yy}"/><text x="${pad.l - 6}" y="${yy + 3.5}" text-anchor="end">${esc(tick((rmax * k) / 4))}</text>`;
			svg += `<text x="${Wd - pad.r + 6}" y="${yy + 3.5}" class="is-profit">${esc(tick(pmin + ((pmax - pmin) * k) / 4))}</text>`;
		}
		const every = Math.max(1, Math.ceil(n / Math.floor(iw / (big ? 22 : 26))));
		d.days.forEach((s, i) => {
			if (i % every === 0) svg += `<text x="${x(i)}" y="${H - 5}" text-anchor="middle">${esc(String(date_obj(s).getDate()).padStart(2, "0"))}</text>`;
		});
		svg += `</g><g>`;
		d.days.forEach((s, i) => {
			const v = d.revenue[i];
			if (!v) return;
			const h = Math.max(1, pad.t + ih - yr(v));
			svg += `<rect class="bo-dw-bar" x="${x(i) - bw / 2}" y="${yr(v)}" width="${bw}" height="${h}" rx="2"><title>${esc(frappe.datetime.str_to_user(s))}: ${esc(money(v))} / ${esc(money(d.profit[i]))}</title></rect>`;
		});
		const pts = d.days.map((s, i) => (d.profit[i] == null ? null : [x(i), yp(d.profit[i])])).filter(Boolean);
		if (pts.length) {
			svg += `<path class="bo-dw-line" d="${pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("")}"/>`;
			if (pts.length <= 40) svg += pts.map((p) => `<circle class="bo-dw-dot" cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.6"/>`).join("");
		}
		svg += `</g></svg>`;
		const s = d.stats || {};
		const on = (o) => (o && o.date ? day_label(o.date, { day: "numeric", month: "long" }) : "");
		el.innerHTML =
			`<div class="bo-dw-keys"><span><i class="bo-dw-c1"></i>${esc(__("Sales turnover"))}</span><span><i class="bo-dw-line-key"></i>${esc(__("Gross profit"))}</span>` +
			`<span class="bo-dw-muted">${esc(d.period === "day" ? __("Last 30 days") : __("This month"))}</span></div>` +
			`<div class="bo-dw-plot">${svg}</div>` +
			(big
				? `<div class="bo-dw-stats">${stat(__("Average turnover per day"), money(s.avg_revenue))}${stat(__("Average gross profit per day"), money(s.avg_profit))}` +
				  `${stat(__("Largest turnover of a day"), money(s.max && s.max.value), on(s.max))}${stat(__("Smallest turnover of a day"), money(s.min && s.min.value), on(s.min))}</div>`
				: `<div class="bo-dw-stats is-row">${stat(__("Average per day"), money(s.avg_revenue))}${stat(__("Max"), money(s.max && s.max.value), on(s.max))}</div>`);
	};

	W.sales_by_line = function (el, d) {
		currency = d.currency || "";
		el.innerHTML = `<div class="bo-dw-split">${donut(d.parts, d.total, 128)}${legend(d.parts, d.total)}</div><div class="bo-dw-foot">${esc(period_label(d.period))}</div>`;
	};

	W.gross_margin = function (el, d, w) {
		currency = d.currency || "";
		const tone = d.margin == null ? "" : d.margin < 0 ? "bad" : "good";
		el.innerHTML =
			size_of(w) === "s"
				? `<div class="bo-dw-margin"><b class="is-${tone}">${esc(pct(d.margin))}</b><span>${esc(period_label(d.period))}</span></div>`
				: `<div class="bo-dw-margin is-row">${icon("trending")}<span>${esc(period_label(d.period))} · ${esc(money(d.gross_profit))} ${esc(__("of"))} ${esc(money(d.revenue))}</span><b class="bo-dw-chip is-${tone}">${esc(pct(d.margin))}</b></div>`;
	};

	// ------------------------------------------------------------------ budget

	function plan_card(label, ic, c) {
		return (
			`<div class="bo-dw-card">${icon(ic)}<div class="bo-dw-card-b"><div class="bo-dw-card-h">${esc(label)}</div>` +
			`<div class="bo-dw-pf"><span class="bo-dw-tag">${esc(__("Plan"))}</span><b>${esc(money(c.plan))}</b></div>` +
			`<div class="bo-dw-pf"><span class="bo-dw-tag">${esc(__("Actual"))}</span><b>${esc(money(c.fact))}</b></div></div>` +
			`<b class="bo-dw-chip is-${c.tone || "none"}">${esc(pct(c.percent))}</b></div>`
		);
	}

	function hbars(rows) {
		const max = Math.max(1, ...rows.flatMap((r) => [r.plan, r.fact]));
		return `<div class="bo-dw-hbars">${rows
			.map(
				(r) =>
					`<div class="bo-dw-hbar"><span class="bo-dw-hbar-l" title="${esc(r.label)}">${esc(r.label)}</span><div>` +
					`<div class="bo-dw-hb is-plan" style="width:${(Math.max(0, r.plan) / max) * 100}%"></div><small>${esc(money(r.plan, true))}</small>` +
					`<div class="bo-dw-hb is-fact" style="width:${(Math.max(0, r.fact) / max) * 100}%"></div><small>${esc(money(r.fact, true))}</small></div></div>`
			)
			.join("")}</div>`;
	}

	W.budget = function (el, d, w) {
		currency = d.currency || "";
		const cards = `<div class="bo-dw-cards">${plan_card(__("Revenues"), "wallet", d.income)}${plan_card(__("Operating expenses"), "cash", d.expense)}${plan_card(__("Operating result"), "chart", d.result)}</div>`;
		if (size_of(w) !== "xl") {
			el.innerHTML = cards.replace("bo-dw-cards", "bo-dw-cards is-col") + `<div class="bo-dw-foot">${esc(period_label(d.period))}</div>`;
			return;
		}
		const dev = d.deviations.length
			? `<table class="bo-dw-table"><thead><tr><th>${esc(__("Budget item"))}</th><th class="num">${esc(__("Plan"))}</th><th class="num">${esc(__("Actual"))}</th><th class="num">${esc(__("Variance"))}</th></tr></thead><tbody>${d.deviations
					.map((r) => `<tr><td>${esc(r.label)}</td><td class="num">${esc(money(r.plan, true))}</td><td class="num">${esc(money(r.fact, true))}</td><td class="num${r.deviation > 0 ? " is-bad" : ""}">${r.deviation > 0 ? "+" : ""}${esc(money(r.deviation, true))}</td></tr>`)
					.join("")}</tbody></table>`
			: `<p class="bo-dw-muted">${esc(__("No expense items in the plan"))}</p>`;
		const t = d.taxes;
		const tax = t
			? `<div class="bo-dw-tax"><div>${stat(__("Plan"), money(t.plan))}${stat(__("Actual"), money(t.fact))}${stat(__("Variance"), (t.deviation > 0 ? "+" : "") + money(t.deviation), "", t.deviation > 0 ? "is-bad" : "")}</div>` +
			  `<table class="bo-dw-table"><tbody>${t.rows.map((r) => `<tr><td>${esc(r.label)}</td><td class="num">${esc(money(r.plan, true))}</td><td class="num">${esc(money(r.fact, true))}</td></tr>`).join("")}</tbody></table></div>`
			: `<p class="bo-dw-muted">${esc(__("No tax plan for the period"))}</p>`;
		el.innerHTML =
			cards +
			`<div class="bo-dw-row"><section class="bo-dw-sec is-grow"><h4>${esc(__("Plan and actual by business line"))}<span class="bo-dw-keys"><span><i class="bo-dw-c3"></i>${esc(__("Plan"))}</span><span><i class="bo-dw-c1"></i>${esc(__("Actual"))}</span></span></h4>${hbars(d.lines)}</section>` +
			`<section class="bo-dw-sec"><h4>${esc(__("Income plan fulfilment"))}</h4>${ring(d.income.percent, 108, d.income.tone)}</section></div>` +
			`<div class="bo-dw-row"><section class="bo-dw-sec is-grow"><h4>${esc(__("Deviations by item"))}</h4>${dev}</section><section class="bo-dw-sec is-grow"><h4>${esc(__("Tax burden"))}</h4>${tax}</section></div>`;
	};

	// ------------------------------------------------------------------ payment plan

	function forecast_svg(d, big) {
		const Wd = big ? 430 : 330, H = big ? 170 : 104;
		const pad = { l: 50, r: 10, t: 10, b: big ? 30 : 18 };
		const iw = Wd - pad.l - pad.r, ih = H - pad.t - pad.b;
		const vals = d.forecast;
		const step = nice((Math.max(0, ...vals) - Math.min(0, ...vals)) / 4 || 1);
		const max = Math.ceil(Math.max(0, ...vals) / step) * step || step, min = Math.floor(Math.min(0, ...vals) / step) * step;
		const ticks = Math.round((max - min) / step);
		const y = (v) => pad.t + ih - ((v - min) / (max - min || 1)) * ih;
		const x = (i) => pad.l + (iw * i) / Math.max(1, vals.length - 1);
		const y0 = y(0);
		const id = "bo-dw-" + Math.random().toString(36).slice(2);
		let svg = `<svg class="bo-dw-svg" viewBox="0 0 ${Wd} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${esc(__("Cash balance forecast for 7 days"))}">`;
		svg += `<defs><clipPath id="${id}p"><rect x="0" y="0" width="${Wd}" height="${y0}"/></clipPath><clipPath id="${id}n"><rect x="0" y="${y0}" width="${Wd}" height="${H}"/></clipPath></defs><g class="bo-dw-grid">`;
		for (let k = 0; k <= ticks; k++) {
			const v = min + step * k, yy = Math.round(y(v)) + 0.5;
			svg += `<line x1="${pad.l}" x2="${Wd - pad.r}" y1="${yy}" y2="${yy}"${v === 0 ? ' class="is-zero"' : ""}/><text x="${pad.l - 6}" y="${yy + 3.5}" text-anchor="end">${esc(tick(v))}</text>`;
		}
		d.days.forEach((s, i) => {
			svg += `<text x="${x(i)}" y="${H - (big ? 16 : 4)}" text-anchor="middle">${esc(day_label(s, { day: "numeric", month: "short" }))}</text>`;
			if (big) svg += `<text x="${x(i)}" y="${H - 4}" text-anchor="middle">${esc(day_label(s, { weekday: "short" }))}</text>`;
		});
		const pts = vals.map((v, i) => [x(i), y(v)]);
		const line = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
		const area = `${line}L${x(vals.length - 1)},${y0}L${x(0)},${y0}Z`;
		svg += `</g><path class="bo-dw-area" d="${area}" clip-path="url(#${id}p)"/><path class="bo-dw-area is-neg" d="${area}" clip-path="url(#${id}n)"/>`;
		svg += `<path class="bo-dw-line is-cash" d="${line}" clip-path="url(#${id}p)"/><path class="bo-dw-line is-neg" d="${line}" clip-path="url(#${id}n)"/>`;
		svg += pts.map((p, i) => `<circle class="bo-dw-dot${vals[i] < 0 ? " is-neg" : ""}" cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="3.2"><title>${esc(frappe.datetime.str_to_user(d.days[i]))}: ${esc(money(vals[i]))}</title></circle>`).join("");
		return svg + `</svg>`;
	}

	const STATUS = () => ({ paid: [__("Paid in full"), "good", "check"], due: [__("To pay"), "warn", "clock"], planned: [__("Scheduled"), "plan", "calendar"] });

	W.payment_plan = function (el, d, w) {
		currency = d.currency || "";
		const big = size_of(w) === "xl";
		const card = (ic, label, value, cls) => `<div class="bo-dw-card is-pay${cls ? " " + cls : ""}">${icon(ic)}<div class="bo-dw-card-b"><div class="bo-dw-card-h">${esc(label)}</div><b>${esc(money(value))}</b></div></div>`;
		const cards = card("calendar", __("Planned payments"), d.planned) + card("inbox", __("Expected receipts"), d.receipts) + card("alert", d.first_gap ? `${__("Cash gap")} · ${day_label(d.first_gap.date, { day: "numeric", month: "short" })}` : __("Cash gap"), d.first_gap ? d.first_gap.shortfall : d.gap, d.first_gap || d.gap > 0 ? "is-bad" : "");
		const head = `<section class="bo-dw-sec is-grow"><h4>${esc(__("Cash balance forecast for 7 days"))}</h4><div class="bo-dw-plot">${forecast_svg(d, big)}</div></section>`;
		if (!big) {
			el.innerHTML = `<div class="bo-dw-cards is-3">${cards}</div><div class="bo-dw-plot">${forecast_svg(d, false)}</div>`;
			return;
		}
		let cal = "";
		let day = null;
		const st = STATUS();
		const sums = {};
		d.calendar.forEach((r) => (sums[r.date] = (sums[r.date] || 0) + r.amount));
		d.calendar.forEach((r) => {
			if (r.date !== day) {
				day = r.date;
				cal += `<tr class="bo-dw-day"><td colspan="2">${esc(day_label(r.date, { day: "numeric", month: "long", weekday: "short" }))}</td><td class="num" colspan="2">${esc(__("Total"))}: ${esc(money(sums[r.date]))}</td></tr>`;
			}
			const [label, tone, ic] = st[r.status];
			cal += `<tr><td>${esc(r.counterparty_label)}</td><td class="bo-dw-ell" title="${esc(r.document_label)}">${esc(r.document_label)}</td><td class="num">${esc(money(r.amount))}</td><td><span class="bo-dw-chip is-${tone}">${icon(ic)}${esc(label)}${r.overdue ? " · " + esc(__("overdue")) : ""}</span></td></tr>`;
		});
		el.innerHTML =
			`<div class="bo-dw-row">${head}<div class="bo-dw-cards is-col">${cards}</div></div>` +
			`<section class="bo-dw-sec is-grow"><h4>${esc(__("Payment calendar"))}</h4>` +
			(cal
				? `<div class="bo-dw-scroll"><table class="bo-dw-table is-cal"><thead><tr><th>${esc(__("Counterparty"))}</th><th>${esc(__("Payment purpose"))}</th><th class="num">${esc(__("Amount"))}</th><th>${esc(__("Status"))}</th></tr></thead><tbody>${cal}</tbody></table></div>`
				: `<p class="bo-dw-muted">${esc(__("No payments for 7 days"))}</p>`) +
			`<span class="bo-dw-link"${open_attr(d.open)}>${esc(__("Open the calendar"))} ›</span></section>`;
	};

	// ------------------------------------------------------------------ receivables and payables

	W.debts = function (el, d, w) {
		currency = d.currency || "";
		const big = size_of(w) === "xl";
		const rc = d.receivables, pb = d.payables;
		const total = (label, ic, x, target) =>
			`<div class="bo-dw-card is-debt"${open_attr(target)}>${icon(ic)}<div class="bo-dw-card-b"><div class="bo-dw-card-h">${esc(label)}</div><b class="bo-dw-big">${esc(money(x.total))}</b></div>` +
			`<div class="bo-dw-over${x.overdue ? " is-bad" : ""}"><span>${esc(__("Overdue"))}</span><b>${esc(money(x.overdue))}</b></div></div>`;
		const top = `<div class="bo-dw-row">${total(__("Receivables"), "wallet", rc, d.open)}${pb ? total(__("Payables"), "cash", pb, pb.open) : ""}</div>`;
		let terms = "";
		if (pb) {
			const parts = [["soon", __("Within 7 days"), "c1"], ["later", __("Later"), "warn"], ["overdue", __("Overdue"), "bad"]];
			const all = pb.total || 1;
			terms =
				`<section class="bo-dw-sec"${open_attr(pb.open)}><h4>${esc(__("Payables by due date"))}</h4><div class="bo-dw-strip">${parts
					.filter(([k]) => pb[k] > 0)
					.map(([k, l, c]) => `<div class="bo-dw-${c}" style="flex:${pb[k] / all}" title="${esc(l)}: ${esc(money(pb[k]))}">${pb[k] / all > 0.12 ? esc(`${money(pb[k])} (${pct((pb[k] / all) * 100)})`) : ""}</div>`)
					.join("")}</div>` +
				`<div class="bo-dw-keys">${parts.map(([k, l, c]) => `<span><i class="bo-dw-${c}"></i>${esc(l)} — ${esc(money(pb[k]))} (${esc(pct(pb.total ? (pb[k] / pb.total) * 100 : null))})</span>`).join("")}</div></section>`;
		}
		if (!big) {
			el.innerHTML = top + terms;
			return;
		}
		const managers = rc.managers.length
			? `<table class="bo-dw-table"><thead><tr><th>${esc(__("Manager"))}</th><th class="num">${esc(__("Total"))}</th><th class="num">${esc(__("Overdue"))}</th></tr></thead><tbody>${rc.managers
					.map((m) => `<tr><td>${esc(m.label)}</td><td class="num">${esc(money(m.total))}</td><td class="num"><span class="bo-dw-chip is-${m.overdue ? (m.overdue >= m.total / 4 ? "bad" : "warn") : "none"}">${esc(money(m.overdue))}</span></td></tr>`)
					.join("")}</tbody></table>`
			: `<p class="bo-dw-muted">${esc(__("No receivables"))}</p>`;
		el.innerHTML =
			top +
			`<div class="bo-dw-row"><section class="bo-dw-sec is-grow"><h4>${esc(__("Receivables by business line"))}</h4>` +
			(rc.by_line.length ? `<div class="bo-dw-split">${donut(rc.by_line, rc.total, 112)}${legend(rc.by_line, rc.total)}</div>` : `<p class="bo-dw-muted">${esc(__("No receivables"))}</p>`) +
			`</section><section class="bo-dw-sec is-grow"><h4>${esc(__("Receivables by manager"))}</h4>${managers}</section></div>` +
			terms;
	};
	// ------------------------------------------------------------------ overdue payments (T-2779)

	W.overdue_payments = function (el, d, w) {
		const amount = (v, c) => `${fmt(v, 2)} ${c ? get_currency_symbol(c) || c : ""}`;
		const totals = (d.totals || [])
			.map((t) => `<div class="bo-dw-card is-debt"${open_attr(d.open)}>${icon("alert")}<div class="bo-dw-card-b"><div class="bo-dw-card-h">${esc(__("Overdue"))} · ${esc(t.currency)}</div><b class="bo-dw-big">${esc(amount(t.amount, t.currency))}</b></div><div class="bo-dw-over is-bad"><span>${esc(__("Stages"))}</span><b>${esc(t.count)}</b></div></div>`)
			.join("");
		const rows = (d.items || [])
			.map((r) => `<tr><td>${esc(r.counterparty_label)}</td><td class="bo-dw-ell" title="${esc(r.document_label)}">${esc(r.document_label)}</td><td class="num"><span class="bo-dw-chip is-${r.days > 30 ? "bad" : "warn"}">${esc(r.days)} ${esc(__("days"))}</span></td><td class="num">${esc(amount(r.amount, r.currency))}</td></tr>`)
			.join("");
		el.innerHTML =
			`<div class="bo-dw-row">${totals}</div>` +
			(size_of(w) === "m"
				? ""
				: `<section class="bo-dw-sec is-grow"><div class="bo-dw-scroll"><table class="bo-dw-table"><thead><tr><th>${esc(__("Counterparty"))}</th><th>${esc(__("Document"))}</th><th class="num">${esc(__("Overdue"))}</th><th class="num">${esc(__("Rest"))}</th></tr></thead><tbody>${rows}</tbody></table></div>` +
				  `<span class="bo-dw-link"${open_attr(d.open)}>${esc(__("Payment schedule"))} ›</span></section>`);
	};

	// ------------------------------------------------------------------ «Мій ФОП» (T-2887, docs/фоп/режим-фоп.md §6.1)

	const full = (v) => `${fmt(v, 2)} ${cur()}`.trim();
	const dm = (s) => (s ? `${s.slice(8, 10)}.${s.slice(5, 7)}` : "");
	const dmy = (s) => (s ? `${dm(s)}.${s.slice(0, 4)}` : "");
	// a link to a page of the mode: the shell opens the route of data-route (frappe.set_route)
	const go = (route) => ` data-route="${esc(JSON.stringify([route]))}"`;

	W.fop_actions = function (el, d) {
		el.innerHTML = `<div class="bo-dw-actions">${(d.items || [])
			.map((a) => `<button type="button" class="bo-dw-action is-${esc(a.key)}"${go(a.route)}>${icon(a.icon)}<span>${esc(__(a.label))}</span></button>`)
			.join("")}</div>`;
	};

	W.fop_income = function (el, d) {
		currency = d.currency || "";
		const max = Math.max(1, ...d.months);
		const bars = d.months
			.map((v, i) => `<i class="bo-dw-bar${i + 1 === d.month ? " is-now" : ""}" style="height:${Math.max(2, (v / max) * 100)}%" title="${esc(full(v))}"></i>`)
			.join("");
		const change = d.change == null ? "" : `<span class="bo-dw-chip is-${d.change >= 0 ? "good" : "warn"}">${d.change >= 0 ? "+" : ""}${esc(pct(d.change))}</span> <span class="bo-dw-muted">${esc(__("до минулого кварталу"))}</span>`;
		el.innerHTML =
			`<div class="bo-dw-fop-big"${open_attr(d.open)}><span class="bo-dw-muted">${esc(d.quarter_label)}</span><b>${esc(full(d.quarter))}</b><div>${change}</div></div>` +
			`<div class="bo-dw-bars" aria-hidden="true">${bars}</div>` +
			`<div class="bo-dw-stats is-row">${stat(__("Минулий квартал"), full(d.previous))}${stat(d.year_label, full(d.year))}</div>`;
	};

	W.fop_limit = function (el, d, w) {
		currency = d.currency || "";
		const share = d.share == null ? 0 : d.share;
		const tone = d.level || "ok";
		el.innerHTML =
			`<div class="bo-dw-limit is-${esc(tone)}"><div class="bo-dw-limit-h"><b>${esc(pct(d.share))}</b><span>${esc(__("використано з"))} ${esc(full(d.limit))}</span></div>` +
			`<div class="bo-dw-scale" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${esc(Math.min(100, share))}"><i style="width:${Math.min(100, share)}%"></i></div>` +
			`<span class="bo-dw-muted">${esc(__("Залишок"))}: ${esc(full(d.left))}</span></div>` +
			(size_of(w) === "m" ? "" : `<p class="bo-dw-hint">${esc(d.hint)}</p>`);
	};

	W.fop_due = function (el, d, w) {
		currency = d.currency || "";
		const rows = (d.items || [])
			.map((r) => `<li class="${r.overdue ? "is-bad" : ""}"><span class="bo-dw-ell">${esc(r.label)} <span class="bo-dw-muted">${esc(r.period)}</span></span><b>${esc(full(r.amount))}</b><span class="bo-dw-muted">${esc(__("до"))} ${esc(dm(r.deadline))}</span></li>`)
			.join("");
		el.innerHTML = `<ul class="bo-dw-due">${rows}</ul><button type="button" class="bo-btn bo-btn--sm bo-btn--primary bo-dw-pay"${go(d.route)}>${esc(__("Сплатити"))}</button>`;
	};

	W.fop_reports = function (el, d) {
		const tone = { accepted: "good", sent: "plan", rejected: "bad", expired: "bad" }[d.state] || "warn";
		el.innerHTML =
			`<div class="bo-dw-report"${go(d.route)}><b class="bo-dw-ell" title="${esc(d.title)}">${esc(d.title)}${d.period ? ` <span class="bo-dw-muted">${esc(d.period)}</span>` : ""}</b>` +
			`<span>${esc(__("подати до"))} ${esc(dmy(d.deadline))}</span><span class="bo-dw-chip is-${tone}">${esc(__(d.state_label))}</span></div>`;
	};

	W.fop_receipts = function (el, d) {
		currency = d.currency || "";
		const rows = (d.items || [])
			.map((r) => `<tr><td>${esc(dm(r.date))}</td><td class="bo-dw-ell" title="${esc(r.from)}">${esc(r.from)}</td><td class="num">${esc(full(r.amount))}</td><td class="num"><span class="bo-dw-chip is-${r.income ? "good" : "none"}">${esc(r.income ? __("дохід") : __("не дохід"))}</span></td></tr>`)
			.join("");
		el.innerHTML = `<div class="bo-dw-scroll"><table class="bo-dw-table"><tbody>${rows}</tbody></table></div>`;
	};
})();
