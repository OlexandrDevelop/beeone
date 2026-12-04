// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Спільне для оглядів у формах «Номенклатура» і «Контрагенти» (стилі — css/beeone_overview.css):
// форматування чисел і дат, ініціали замість фото, плитка показника і стовпчиковий графік по місяцях.
frappe.provide("beeone_app.overview");

(function () {
	const O = beeone_app.overview;
	O.MONTHS = ["січ", "лют", "бер", "кві", "тра", "чер", "лип", "сер", "вер", "жов", "лис", "гру"];
	const f0 = new Intl.NumberFormat("uk-UA", { maximumFractionDigits: 3 });
	const f2 = new Intl.NumberFormat("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
	O.n = (v) => f0.format(Math.round((+v || 0) * 1000) / 1000 || 0);
	O.m = (v) => f2.format(Math.round((+v || 0) * 100) / 100 || 0);
	O.d = (v) => (v ? frappe.datetime.str_to_user(String(v).slice(0, 10)) : "");
	O.esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	O.initials = (t) => {
		const w = (t || "").replace(/[^\p{L}\p{N} ]/gu, " ").split(/\s+/).filter((x) => /^\p{L}/u.test(x));
		return ((w[0] || "")[0] || "").toUpperCase() + ((w[1] || "")[0] || "").toLowerCase();
	};
	O.month_label = (key) => {
		const [yy, mm] = key.split("-");
		return `${O.MONTHS[+mm - 1]} ${yy}`;
	};
	O.tile = (label, value, sub, cls = "") =>
		`<div class="it-kpi ${cls}"><div class="l">${label}</div><div class="v">${value}</div><div class="s">${sub || "&nbsp;"}</div></div>`;

	// Один ряд по місяцях: тонкі стовпчики з заокругленим верхом (поточний місяць — акцент), підпис лише найбільшого
	// і поточного, підказка при наведенні на всю колонку. months: [{month: "рррр-мм", value, tip}]; fmt — підпис значення.
	O.bars = function ($c, months, fmt, aria) {
		$c.empty();
		if (!months.some((m) => m.value > 0)) return false;
		const W = Math.max(240, Math.round($c.width())), H = 150, top = 16, bottom = 20;
		const n = months.length, bw = W / n, gap = Math.max(4, Math.round(bw / 3));
		const max = Math.max(...months.map((m) => m.value), 0) || 1;
		const ih = H - top - bottom;
		const imax = months.findIndex((m) => m.value === max);
		const parts = [`<line x1="0" x2="${W}" y1="${H - bottom}" y2="${H - bottom}" stroke="var(--bf-line,#e4e7ec)" stroke-width="1"/>`];
		months.forEach((m, i) => {
			const x = i * bw + gap / 2, w = Math.max(2, bw - gap);
			const h = m.value > 0 ? Math.max(2, (m.value / max) * ih) : 0;
			const y = H - bottom - h, r = Math.min(4, w / 2, h);
			const [yy, mm] = m.month.split("-");
			parts.push(`<rect class="hit" x="${i * bw}" y="${top}" width="${bw}" height="${ih}" data-i="${i}"/>`);
			if (h)
				parts.push(
					`<path class="bar" data-i="${i}" fill="${i === n - 1 ? "var(--bf-accent,#2563eb)" : "var(--bf-accent-line,#b6cbfa)"}" d="M${x},${H - bottom} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${H - bottom} Z"/>`
				);
			if (h && (i === imax || i === n - 1)) parts.push(`<text class="val" x="${x + w / 2}" y="${y - 4}" text-anchor="middle">${O.esc(fmt(m.value))}</text>`);
			parts.push(`<text class="lbl" x="${x + w / 2}" y="${H - 5}" text-anchor="middle">${O.MONTHS[+mm - 1]}${+mm === 1 ? " " + yy.slice(2) : ""}</text>`);
		});
		$c.html(`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${O.esc(aria || "")}">${parts.join("")}</svg><div class="it-tip" hidden></div>`);
		const $tip = $c.find(".it-tip");
		$c.off(".itbars")
			.on("mouseenter.itbars", ".hit", (e) => {
				const i = +e.currentTarget.dataset.i;
				const box = $c[0].getBoundingClientRect(), rr = e.currentTarget.getBoundingClientRect();
				$c.find(".bar").removeClass("hov");
				$c.find(`.bar[data-i="${i}"]`).addClass("hov");
				$tip.html(months[i].tip).css({ left: rr.left - box.left + rr.width / 2, top: 8 }).prop("hidden", false);
			})
			.on("mouseleave.itbars", () => {
				$tip.prop("hidden", true);
				$c.find(".bar").removeClass("hov");
			});
		return true;
	};
})();
