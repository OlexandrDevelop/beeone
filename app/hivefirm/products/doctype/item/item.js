// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма «Номенклатура»: у заголовку назва (без ID), над полями — огляд товару: фото з галереєю, шлях групи, ознаки
// і показники (вільно, резерв, очікується, ціна, собівартість, націнка, продажі, запас у днях). Поля — у вкладках
// «Основне», «Облік і поповнення», «Опис». Праворуч — склади з резервами й очікуваними замовленнями, ціни
// та останні закупівлі, бухоблік з розбіжністю; під полями — продажі за 12 місяців, покупці й останній рух.
// Дані — hivefirm.products.page.item_catalog.item_catalog.get_overview (ті самі, що в каталозі).
frappe.provide("beeone.form");

const IT_API = "hivefirm.products.page.item_catalog.item_catalog.";
const IT_MONTHS = ["січ", "лют", "бер", "кві", "тра", "чер", "лип", "сер", "вер", "жов", "лис", "гру"];

const IT_CSS = `
.it-hero { display: grid; grid-template-columns: 168px minmax(0, 1fr) minmax(0, 560px); gap: 18px; padding: 14px; align-items: start; }
.it-photo { width: 168px; }
.it-ph { width: 168px; height: 168px; border-radius: 10px; background: var(--bf-surface-2, #f1f4f8); display: flex; align-items: center;
	justify-content: center; overflow: hidden; position: relative; }
.it-ph img { max-width: 100%; max-height: 100%; object-fit: contain; }
.it-ph .ini { font-size: 44px; font-weight: 600; color: var(--bf-line-hover, #94a3b8); letter-spacing: -1px; }
.it-ph .up { position: absolute; right: 6px; bottom: 6px; opacity: 0; transition: opacity .15s; }
.it-ph:hover .up, .it-ph.empty .up { opacity: 1; }
.it-thumbs { display: flex; gap: 5px; margin-top: 6px; flex-wrap: wrap; }
.it-thumbs img { width: 36px; height: 36px; border-radius: 6px; object-fit: cover; border: 2px solid transparent; cursor: pointer;
	background: var(--bf-surface-2, #f1f4f8); }
.it-thumbs img.on { border-color: var(--bf-accent, #2563eb); }
.it-id { min-width: 0; }
.it-path { font-size: 12px; color: var(--bf-label, #64748b); margin-bottom: 4px; }
.it-path a { color: inherit; cursor: pointer; }
.it-path a:hover { color: var(--bf-accent, #2563eb); }
.it-name { font-size: 19px; font-weight: 650; line-height: 1.25; color: var(--bf-text, #0f172a); word-break: break-word; }
.it-full { font-size: 12.5px; color: var(--bf-label, #64748b); margin-top: 3px; }
.it-chips { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 10px; }
.it-chip { font-size: 11.5px; padding: 2px 8px; border-radius: 10px; background: var(--bf-surface-2, #f1f4f8); color: var(--bf-text, #0f172a);
	white-space: nowrap; }
.it-chip b { font-weight: 500; color: var(--bf-label, #64748b); margin-right: 3px; }
.it-chip.off { background: var(--bf-err-weak, #fdecec); color: var(--bf-err, #b42318); }
.it-chip.copy { cursor: copy; }
.it-acts { display: flex; gap: 6px; margin-top: 12px; flex-wrap: wrap; }
.it-btn { height: 28px; border: 1px solid var(--bf-line-ctl, #cbd5e1); background: var(--bf-surface, #fff); border-radius: 7px; padding: 0 10px;
	font: inherit; font-size: 12.5px; color: var(--bf-text, #0f172a); cursor: pointer; white-space: nowrap; }
.it-btn:hover { border-color: var(--bf-accent, #2563eb); color: var(--bf-accent, #2563eb); }
.it-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
.it-kpi { border: 1px solid var(--bf-line, #e4e7ec); border-radius: 9px; padding: 8px 10px; min-width: 0; }
.it-kpi .l { font-size: 11px; color: var(--bf-label, #64748b); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.it-kpi .v { font-size: 18px; font-weight: 650; font-variant-numeric: tabular-nums; margin-top: 2px; white-space: nowrap; overflow: hidden;
	text-overflow: ellipsis; color: var(--bf-text, #0f172a); }
.it-kpi .s { font-size: 11px; color: var(--bf-label, #64748b); margin-top: 1px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.it-kpi.warn .v { color: var(--bf-warn, #8a5300); }
.it-kpi.bad .v { color: var(--bf-err, #b42318); }
.it-kpi.acc .v { color: var(--bf-accent, #2563eb); }
.it-kpi .z { color: var(--bf-line-hover, #94a3b8); }
.it-cols { display: grid; grid-template-columns: minmax(0, 1fr) 380px; gap: 10px; align-items: start; }
.it-left, .it-side { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.it-sec { padding: 11px 14px; }
.it-sec + .it-sec { border-top: 1px solid var(--bf-line, #e4e7ec); }
.it-sec h4 { margin: 0 0 8px; font-size: 11px; text-transform: uppercase; letter-spacing: .05em; color: var(--bf-label, #64748b); font-weight: 600;
	display: flex; align-items: center; gap: 6px; }
.it-sec h4 a { margin-left: auto; text-transform: none; letter-spacing: 0; font-weight: 500; color: var(--bf-accent, #2563eb); cursor: pointer; }
.it-t { width: 100%; border-collapse: collapse; font-size: 12.5px; font-variant-numeric: tabular-nums; }
.it-t th { white-space: nowrap; font-weight: 500; font-size: 11px; color: var(--bf-label, #64748b); text-align: left; padding: 0 0 4px; }
.it-t td + td, .it-t th + th { padding-left: 10px; }
.it-t td { padding: 3px 0; border-top: 1px solid var(--bf-row-line, #f1f5f9); white-space: nowrap; }
.it-t .r { text-align: right; padding-left: 10px; }
.it-t td.el { max-width: 0; width: 100%; overflow: hidden; text-overflow: ellipsis; }
.it-t a { cursor: pointer; color: var(--bf-text, #0f172a); }
.it-t a:hover { color: var(--bf-accent, #2563eb); }
.it .free { font-weight: 600; }
.it .rs { color: var(--bf-warn, #8a5300); }
.it .inc { color: var(--bf-accent, #2563eb); }
.it .neg { color: var(--bf-err, #b42318); font-weight: 600; }
.it .pos { color: var(--bf-ok, #0f766e); }
.it .z { color: var(--bf-line-hover, #94a3b8); }
.it-bar { height: 6px; border-radius: 3px; background: var(--bf-surface-2, #edf0f4); overflow: hidden; display: flex; gap: 2px; margin: 8px 0 4px; }
.it-bar i { display: block; height: 100%; border-radius: 3px; }
.it-legend { display: flex; gap: 12px; font-size: 11px; color: var(--bf-label, #64748b); flex-wrap: wrap; }
.it-legend span::before { content: ""; display: inline-block; width: 8px; height: 8px; border-radius: 2px; margin-right: 4px; background: var(--c); }
.it-alert { background: var(--bf-err-weak, #fdecec); color: var(--bf-err, #b42318); border-radius: 7px; padding: 6px 9px; font-size: 12px; margin-top: 8px; }
.it-ok { background: var(--bf-ok-weak, #dcf5ef); color: var(--bf-ok, #0f766e); border-radius: 7px; padding: 6px 9px; font-size: 12px; margin-top: 8px; }
.it-empty { color: var(--bf-line-hover, #94a3b8); font-size: 12.5px; }
.it-chart { position: relative; }
.it-chart svg { display: block; height: 150px; overflow: visible; }
.it-chart .lbl { font-size: 10.5px; fill: var(--bf-label, #64748b); }
.it-chart .val { font-size: 10.5px; fill: var(--bf-text, #0f172a); font-weight: 600; }
.it-chart .hit { fill: transparent; cursor: default; }
.it-chart .hit:hover + .bar, .it-chart .bar.hov { opacity: .8; }
.it-tip { position: absolute; pointer-events: none; background: var(--bf-text, #0f172a); color: var(--bf-surface, #fff); font-size: 11.5px;
	padding: 5px 8px; border-radius: 6px; white-space: nowrap; transform: translate(-50%, -100%); z-index: 3; font-variant-numeric: tabular-nums; }
.it-two { display: grid; grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr); gap: 0; }
.it-two > .it-sec + .it-sec { border-top: 0; border-left: 1px solid var(--bf-line, #e4e7ec); }
.bf-form--catalog [data-fieldname="full_name"] textarea { height: 58px !important; min-height: 58px; }
.bf-form--catalog [data-fieldname="description"] textarea, .bf-form--catalog [data-fieldname="comment"] textarea { height: 110px !important; }
@media (max-width: 1280px) {
	.it-hero { grid-template-columns: 140px minmax(0, 1fr); }
	.it-photo, .it-ph { width: 140px; } .it-ph { height: 140px; }
	.it-kpis { grid-column: 1 / -1; }
	.it-cols { grid-template-columns: minmax(0, 1fr); }
}
`;

beeone.form.COMMANDS = beeone.form.COMMANDS || {};
beeone.form.COMMANDS.Item = [
	{
		name: "catalog",
		label: __("Відкрити в каталозі"),
		icon: "list",
		run: (frm) => {
			frappe.route_options = { group: frm.doc.is_group ? frm.doc.name : frm.doc.parent_item };
			frappe.set_route("item-catalog");
		},
	},
];

frappe.ui.form.on("Item", {
	setup(frm) {
		frappe.dom.set_style(IT_CSS, "item-form");
		beeone.form.LAYOUTS[frm.doctype] = {
			kind: "catalog",
			head: ["item_name"],
			groups: [
				{
					key: "main",
					label: "Основне",
					fields: ["item_name", "item_type", "parent_item", "full_name", "sku", "stock_uom", "category", "vat_rate", "customs_code", "service_code", "item_code", "disabled"],
				},
				{
					key: "stock",
					label: "Облік і поповнення",
					fields: [
						"min_stock", "order_multiple", "replenishment_method", "write_off_method", "weight", "standard_duration_hours",
						"use_variants", "use_batches", "use_serial_numbers", "is_returnable_packaging", "deposit_price",
					],
				},
				{ key: "desc", label: "Опис", fields: ["description", "comment"] },
				{ key: "more", label: "Additional fields", fields: ["is_group", "image"] },
			],
			tables: [],
			totals: [],
		};
		frm.set_query("parent_item", () => ({ filters: { is_group: 1, name: ["!=", frm.doc.name || ""] } }));
	},

	refresh(frm) {
		setTimeout(() => item_overview(frm), 0);
	},
});

function item_overview(frm) {
	if (!frm.bf_done || frm !== window.cur_frm) return;
	const $body = $(frm.layout.wrapper).find(".bf-body").first();
	if (!$body.length) return;
	if (!frm.it_view || !$.contains(document, frm.it_view.$hero[0]) || !$body.find(".it-hero").length) {
		$body.find(".it-hero, .it-cols").remove();
		frm.it_view = new ItemView(frm, $body);
	}
	frm.it_view.load();
}

class ItemView {
	constructor(frm, $body) {
		this.frm = frm;
		this.$hero = $(`<section class="bf-card it it-hero"></section>`);
		this.$cols = $(`<div class="it it-cols"><div class="it-left"></div><div class="it-side"></div></div>`);
		$body.prepend(this.$cols).prepend(this.$hero);
		this.$cols.find(".it-left").append($body.children(".bf-header, .bf-main"));
		this.$charts = $(`<section class="bf-card it-hist"></section>`).appendTo(this.$cols.find(".it-left"));
		this.$side = this.$cols.find(".it-side");
		this.fmt0 = new Intl.NumberFormat("uk-UA", { maximumFractionDigits: 3 });
		this.fmt2 = new Intl.NumberFormat("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
		this.$hero.add(this.$cols).on("click", "[data-act]", (e) => this.act(e.currentTarget.dataset));
	}

	load() {
		const frm = this.frm;
		const key = `${frm.doc.name}|${frm.doc.modified}`;
		if (frm.is_new()) {
			this.data = this.group = null;
			this.key = key;
			this.render();
			return;
		}
		if (frm.doc.is_group) {
			this.data = null;
			if (this.key === key && this.group) return this.render();
			this.key = key;
			this.group = null;
			frappe.call({ method: IT_API + "get_rows", args: { params: { group: frm.doc.name } } }).then((r) => {
				if (this.key !== key) return;
				this.group = r.message.totals;
				this.group.rights = r.message.rights;
				this.render();
			});
			this.render();
			return;
		}
		if (this.key === key && this.data) return this.render();
		this.key = key;
		frappe.call({ method: IT_API + "get_overview", args: { item: frm.doc.name } }).then((r) => {
			if (this.key !== key) return;
			this.data = r.message;
			this.render();
		});
		this.render();
	}

	// ---------------------------------------------------------------- formatting
	n(v) {
		return this.fmt0.format(Math.round((+v || 0) * 1000) / 1000 || 0);
	}
	m(v) {
		return this.fmt2.format(Math.round((+v || 0) * 100) / 100 || 0);
	}
	d(v) {
		return v ? frappe.datetime.str_to_user(String(v).slice(0, 10)) : "";
	}
	esc(v) {
		return frappe.utils.escape_html(v == null ? "" : String(v));
	}
	initials(t) {
		const w = (t || "").replace(/[^\p{L}\p{N} ]/gu, " ").split(/\s+/).filter((x) => /^\p{L}/u.test(x));
		return ((w[0] || "")[0] || "").toUpperCase() + ((w[1] || "")[0] || "").toLowerCase();
	}
	uom(u) {
		const map = { штука: "шт", кілограм: "кг", метр: "м", літр: "л", упаковка: "уп", "квадратний метр": "м²", "кубічний метр": "м³", тонна: "т" };
		return map[(u || "").toLowerCase()] || u || "";
	}

	// ---------------------------------------------------------------- render
	render() {
		const doc = this.frm.doc;
		const c = this.data;
		this.$hero.html(this.hero(doc, c));
		const show = !!c;
		this.$side.toggle(show).html(show ? this.side(c) : "");
		this.$charts.toggle(show).html(show ? this.history(c) : "");
		this.$cols.css("grid-template-columns", show ? "" : "minmax(0, 1fr)");
		$(this.frm.layout.wrapper).find('.bf-main > .bf-tabs .bf-tab[data-grp="stock"]').toggle(!doc.is_group);
		if (show) this.wire_chart();
	}

	hero(doc, c) {
		const esc = (v) => this.esc(v);
		const images = c ? c.images : doc.image ? [doc.image] : [];
		const img = images[this.img_i || 0] || images[0];
		const photo = `<div class="it-photo"><div class="it-ph ${img ? "" : "empty"}">${
			img ? `<img src="${esc(img)}">` : `<span class="ini">${esc(this.initials(doc.item_name) || "?")}</span>`
		}${doc.__islocal ? "" : `<button class="it-btn up" data-act="upload">＋ ${__("Фото")}</button>`}</div>${
			images.length > 1
				? `<div class="it-thumbs">${images.map((u, i) => `<img data-act="img" data-i="${i}" class="${u === img ? "on" : ""}" src="${esc(u)}">`).join("")}</div>`
				: ""
		}</div>`;

		const path = c && c.group_path.length
			? c.group_path.map((g) => `<a data-act="group" data-g="${esc(g.name)}">${esc(g.title)}</a>`).join(" › ")
			: "";
		const $type = this.frm.fields_dict.item_type && this.frm.fields_dict.item_type.$input;
		const type = doc.item_type && $type ? $type.find("option:selected").text() || doc.item_type : "";
		const chips = [];
		if (doc.disabled) chips.push(`<span class="it-chip off">${__("Вимкнено")}</span>`);
		if (doc.is_group) chips.push(`<span class="it-chip">${__("Група")}</span>`);
		if (type && !doc.is_group) chips.push(`<span class="it-chip">${esc(type)}</span>`);
		if (doc.item_code) chips.push(`<span class="it-chip copy" data-act="copy" data-v="${esc(doc.item_code)}" title="${__("Копіювати")}"><b>${__("Код")}</b>${esc(doc.item_code)}</span>`);
		if (doc.sku) chips.push(`<span class="it-chip copy" data-act="copy" data-v="${esc(doc.sku)}" title="${__("Копіювати")}"><b>${__("Арт.")}</b>${esc(doc.sku)}</span>`);
		((c && c.barcodes) || []).forEach((b) => chips.push(`<span class="it-chip copy" data-act="copy" data-v="${esc(b)}"><b>${__("ШК")}</b>${esc(b)}</span>`));
		if (doc.stock_uom && !doc.is_group) chips.push(`<span class="it-chip"><b>${__("Од.")}</b>${esc(this.uom(doc.stock_uom))}</span>`);
		if (doc.use_batches) chips.push(`<span class="it-chip">${__("Партії")}</span>`);
		if (doc.use_serial_numbers) chips.push(`<span class="it-chip">${__("Серійні номери")}</span>`);
		if (doc.use_variants) chips.push(`<span class="it-chip">${__("Характеристики")}</span>`);
		const acts = doc.__islocal
			? ""
			: doc.is_group
			? `<div class="it-acts">
				<button class="it-btn" data-act="group" data-g="${esc(doc.name)}">${__("Відкрити в каталозі")}</button>
				<button class="it-btn" data-act="new_item">＋ ${__("Позиція в групі")}</button>
				<button class="it-btn" data-act="new_group">＋ ${__("Підгрупа")}</button>
			</div>`
			: `<div class="it-acts">
				<button class="it-btn" data-act="sell">${__("Замовлення покупця")}</button>
				<button class="it-btn" data-act="buy">${__("Замовити постачальнику")}</button>
				<button class="it-btn" data-act="price">${__("Встановити ціну")}</button>
				<button class="it-btn" data-act="report">${__("Залишки")}</button>
			</div>`;
		const id = `<div class="it-id">${path ? `<div class="it-path">${path}</div>` : ""}
			<div class="it-name">${esc(doc.item_name || __("Нова позиція"))}</div>
			${doc.full_name && doc.full_name !== doc.item_name ? `<div class="it-full">${esc(doc.full_name)}</div>` : ""}
			<div class="it-chips">${chips.join("")}</div>${acts}</div>`;
		const right = c ? this.kpis(doc, c) : doc.is_group ? this.group_kpis() : doc.__islocal ? "" : `<div class="it-kpis">${this.skeleton()}</div>`;
		return photo + id + right;
	}

	group_kpis() {
		const g = this.group;
		if (!g) return `<div class="it-kpis">${this.skeleton()}</div>`;
		const tile = (label, value, sub, cls = "") =>
			`<div class="it-kpi ${cls}"><div class="l">${label}</div><div class="v">${value}</div><div class="s">${sub || "&nbsp;"}</div></div>`;
		return `<div class="it-kpis">${[
			tile(__("Позицій"), this.n(g.count), __("з підгрупами")),
			tile(__("Залишок"), this.n(g.total), g.reserve ? `${__("резерв")} ${this.n(g.reserve)}` : __("усі одиниці разом")),
			tile(__("Очікується"), g.expected ? "+" + this.n(g.expected) : `<span class="z">—</span>`, "", g.expected ? "acc" : ""),
			tile(__("Продано за 30 днів"), this.n(g.sold), ""),
			g.rights.ledger ? tile(__("Бухоблік, сума"), this.m(g.acc_amount), __("рахунки запасів")) : "",
			g.rights.ledger ? tile(__("Розбіжності"), g.ledger_diff ? this.n(g.ledger_diff) : "0", __("позицій: бухоблік ≠ склад"), g.ledger_diff ? "bad" : "") : "",
		].join("")}</div>`;
	}

	skeleton() {
		return Array.from({ length: 8 }, () => `<div class="it-kpi"><div class="l">&nbsp;</div><div class="v z">…</div><div class="s">&nbsp;</div></div>`).join("");
	}

	kpis(doc, c) {
		const st = c.stock;
		const sale = c.prices.find((p) => !/закуп/i.test(p.label)) || null;
		const markup = sale && c.cost ? Math.round((sale.value / c.cost - 1) * 100) : null;
		const tile = (label, value, sub, cls = "") =>
			`<div class="it-kpi ${cls}"><div class="l">${label}</div><div class="v">${value}</div><div class="s">${sub || "&nbsp;"}</div></div>`;
		const u = this.esc(this.uom(c.uom));
		const free_cls = st.free < -0.0005 ? "bad" : c.min_stock && st.free < c.min_stock ? "warn" : "";
		return `<div class="it-kpis">${[
			tile(__("Вільно"), `${this.n(st.free)} <span class="z" style="font-size:12px;font-weight:500">${u}</span>`, `${__("всього")} ${this.n(st.total)}${c.min_stock ? ` · ${__("мін.")} ${this.n(c.min_stock)}` : ""}`, free_cls),
			tile(__("Резерв"), st.reserve ? this.n(st.reserve) : `<span class="z">—</span>`, c.reserves.length ? `${c.reserves.length} ${__("замовл.")}` : ""),
			tile(__("Очікується"), st.expected ? "+" + this.n(st.expected) : `<span class="z">—</span>`, c.expected.length ? `${__("до")} ${this.d(c.expected[c.expected.length - 1].date) || "—"}` : "", st.expected ? "acc" : ""),
			tile(__("Вистачить на"), c.cover_days == null ? `<span class="z">—</span>` : `${this.n(c.cover_days)} ${__("дн.")}`, __("за темпом 30 днів"), c.cover_days != null && c.cover_days < 7 ? "warn" : ""),
			tile(sale ? this.esc(__(sale.label)) : __("Ціна"), sale ? this.m(sale.value) : `<span class="z">—</span>`, sale && sale.date ? this.d(sale.date) : ""),
			c.rights.cost ? tile(__("Собівартість"), c.cost == null ? `<span class="z">—</span>` : this.m(c.cost), __("з бухобліку, за од.")) : "",
			c.rights.cost ? tile(__("Націнка"), markup == null ? `<span class="z">—</span>` : markup + "%", sale && c.cost ? `+${this.m(sale.value - c.cost)} ${__("з од.")}` : "", markup != null && markup < 15 ? "bad" : "") : "",
			tile(__("Продано за 30 днів"), this.n(c.sold.qty), this.m(c.sold.amount)),
		].join("")}</div>`;
	}

	side(c) {
		const esc = (v) => this.esc(v);
		const st = c.stock;
		const wh = c.warehouses.length
			? `<table class="it-t"><tr><th>${__("Склад")}</th><th class="r">${__("Вільно")}</th><th class="r">${__("Резерв")}</th><th class="r">${__("Всього")}</th></tr>${c.warehouses
					.map(
						(w) =>
							`<tr><td class="el" title="${esc(w.title)}">${esc(w.title)}</td><td class="r ${w.free < 0 ? "neg" : "free"}">${this.n(w.free)}</td><td class="r ${w.reserve ? "rs" : "z"}">${
								w.reserve ? this.n(w.reserve) : "—"
							}</td><td class="r">${this.n(w.total)}</td></tr>`
					)
					.join("")}</table>`
			: `<div class="it-empty">${__("Немає залишку на складах")}</div>`;
		const scale = Math.max(st.total, 0) + Math.max(st.expected, 0) || 1;
		const pct = (v) => Math.max(0, (v / scale) * 100).toFixed(1) + "%";
		const bar =
			scale > 1 || st.total > 0
				? `<div class="it-bar"><i style="width:${pct(st.free)};background:var(--bf-ok,#0f766e)"></i><i style="width:${pct(st.reserve)};background:#d97706"></i><i style="width:${pct(
						st.expected
				  )};background:var(--bf-accent-line,#b6cbfa)"></i></div>
				<div class="it-legend"><span style="--c:var(--bf-ok,#0f766e)">${__("вільно")} ${this.n(st.free)}</span><span style="--c:#d97706">${__("резерв")} ${this.n(
						st.reserve
				  )}</span><span style="--c:var(--bf-accent-line,#b6cbfa)">${__("очікується")} ${this.n(st.expected)}</span></div>`
				: "";
		const docs = (list, dt, cls) =>
			`<table class="it-t">${list
				.map(
					(x) =>
						`<tr><td class="el"><a data-act="doc" data-dt="${dt}" data-dn="${esc(x.order)}">${esc(x.order)}</a>${x.counterparty ? ` · ${esc(x.counterparty)}` : ""}</td><td class="r z">${this.d(
							x.date
						)}</td><td class="r ${cls}">${this.n(x.qty)}</td></tr>`
				)
				.join("")}</table>`;
		const stock = `<section class="bf-card">
			<div class="it-sec"><h4>${__("Залишки по складах")}<a data-act="report">${__("звіт")} ›</a></h4>${wh}${bar}</div>
			${c.reserves.length ? `<div class="it-sec"><h4>${__("Резерви під замовлення")}</h4>${docs(c.reserves, "Customer Order", "rs")}</div>` : ""}
			${c.expected.length ? `<div class="it-sec"><h4>${__("Очікується від постачальників")}</h4>${docs(c.expected, "Supplier Order", "inc")}</div>` : ""}
		</section>`;

		const prices = c.prices.length || c.cost != null
			? `<table class="it-t">${c.prices
					.map((p) => `<tr><td class="el">${esc(__(p.label))}${p.date ? ` <span class="z">${this.d(p.date)}</span>` : ""}</td><td class="r free">${this.m(p.value)}</td></tr>`)
					.join("")}${c.cost != null ? `<tr><td class="el">${__("Собівартість од. (бухоблік)")}</td><td class="r">${this.m(c.cost)}</td></tr>` : ""}</table>`
			: `<div class="it-empty">${__("Цін ще немає")}</div>`;
		const purchases = c.purchases.length
			? `<div class="it-sec"><h4>${__("Останні закупівлі")}</h4><table class="it-t">${c.purchases
					.map(
						(p) =>
							`<tr><td class="el"><a data-act="doc" data-dt="${esc(p.doctype)}" data-dn="${esc(p.name)}" title="${esc(p.counterparty)}">${esc(p.counterparty || p.name)}</a></td><td class="r z">${this.d(
								p.date
							)}</td><td class="r">${this.n(p.qty)}</td><td class="r free">${p.price == null ? "—" : this.m(p.price)}</td></tr>`
					)
					.join("")}</table></div>`
			: "";
		const price_card = `<section class="bf-card"><div class="it-sec"><h4>${__("Ціни")}<a data-act="price">${__("встановити")} ›</a></h4>${prices}</div>${purchases}</section>`;

		let ledger = "";
		if (c.rights.ledger) {
			const at = c.accounting_total || { qty: 0, amount: 0 };
			const diff = Math.round((at.qty - st.total) * 1000) / 1000;
			ledger = `<section class="bf-card"><div class="it-sec"><h4>${__("Бухоблік")}</h4>${
				c.accounting.length
					? `<table class="it-t"><tr><th>${__("Рахунок")}</th><th class="r">${__("К-сть")}</th><th class="r">${__("Сума")}</th></tr>${c.accounting
							.map((a) => `<tr><td>${esc(a.account)}</td><td class="r">${this.n(a.qty)}</td><td class="r">${this.m(a.amount)}</td></tr>`)
							.join("")}</table>`
					: `<div class="it-empty">${__("Немає залишку на рахунках")}</div>`
			}${
				diff
					? `<div class="it-alert">⚠ ${__("Бухоблік")} ${this.n(at.qty)} ≠ ${__("склад")} ${this.n(st.total)}: ${__("різниця")} ${diff > 0 ? "+" : ""}${this.n(diff)}</div>`
					: st.total || at.qty
					? `<div class="it-ok">✓ ${__("Бухоблік збігається зі складом")}</div>`
					: ""
			}</div></section>`;
		}
		return stock + price_card + ledger;
	}

	history(c) {
		const esc = (v) => this.esc(v);
		const total = c.monthly.reduce((s, m) => s + m.qty, 0);
		const chart = c.monthly.length
			? `<div class="it-chart">${total ? "" : `<div class="it-empty">${__("Продажів за рік не було")}</div>`}</div>`
			: "";
		const customers = c.customers.length
			? `<table class="it-t">${c.customers
					.map(
						(x) =>
							`<tr><td class="el"><a data-act="doc" data-dt="Counterparty" data-dn="${esc(x.counterparty)}" title="${esc(x.title)}">${esc(x.title)}</a></td><td class="r">${this.n(x.qty)}</td><td class="r free">${this.m(
								x.amount
							)}</td></tr>`
					)
					.join("")}</table>`
			: `<div class="it-empty">${__("Немає")}</div>`;
		const mv = c.movements.length
			? `<table class="it-t"><tr><th>${__("Дата")}</th><th>${__("Документ")}</th><th>${__("Склад")}</th><th class="r">${__("К-сть")}</th></tr>${c.movements
					.map(
						(x) =>
							`<tr><td class="z">${this.d(x.date)}</td><td class="el"><a data-act="doc" data-dt="${esc(x.doctype)}" data-dn="${esc(x.name)}">${esc(__(x.doctype))} ${esc(x.name)}</a></td><td class="z">${esc(
								x.warehouse
							)}</td><td class="r ${x.qty < 0 ? "neg" : "pos"}" style="font-weight:600">${x.qty > 0 ? "+" : ""}${this.n(x.qty)}</td></tr>`
					)
					.join("")}</table>`
			: `<div class="it-empty">${__("Руху ще не було")}</div>`;
		return `<div class="it-two">
				<div class="it-sec"><h4>${__("Продажі за 12 місяців")} <span style="text-transform:none;letter-spacing:0;font-weight:500">· ${this.n(total)} ${esc(
			this.uom(c.uom)
		)}</span></h4>${chart}</div>
				<div class="it-sec"><h4>${__("Покупці за {0} днів", [c.top_days])}</h4>${customers}</div>
			</div>
			<div class="it-sec"><h4>${__("Останній рух")}<a data-act="report">${__("усі ›")}</a></h4>${mv}</div>`;
	}

	chart_svg(months, W) {
		// один ряд — кількість по місяцях: тонкі стовпчики з заокругленим верхом, підпис лише найбільшого і поточного
		const H = 150, top = 16, bottom = 20, gap = Math.max(4, Math.round(W / months.length / 3));
		const n = months.length;
		const bw = W / n;
		const max = Math.max(...months.map((m) => m.qty), 0) || 1;
		const ih = H - top - bottom;
		const imax = months.findIndex((m) => m.qty === max);
		const parts = [`<line x1="0" x2="${W}" y1="${H - bottom}" y2="${H - bottom}" stroke="var(--bf-line,#e4e7ec)" stroke-width="1"/>`];
		months.forEach((m, i) => {
			const x = i * bw + gap / 2;
			const w = Math.max(2, bw - gap);
			const h = m.qty > 0 ? Math.max(2, (m.qty / max) * ih) : 0;
			const y = H - bottom - h;
			const r = Math.min(4, w / 2, h);
			const [yy, mm] = m.month.split("-");
			parts.push(`<rect class="hit" x="${i * bw}" y="${top}" width="${bw}" height="${ih}" data-i="${i}"/>`);
			if (h)
				parts.push(
					`<path class="bar" data-i="${i}" fill="${i === n - 1 ? "var(--bf-accent,#2563eb)" : "var(--bf-accent-line,#b6cbfa)"}" d="M${x},${H - bottom} V${y + r} Q${x},${y} ${x + r},${y} H${
						x + w - r
					} Q${x + w},${y} ${x + w},${y + r} V${H - bottom} Z"/>`
				);
			if (h && (i === imax || i === n - 1)) parts.push(`<text class="val" x="${x + w / 2}" y="${y - 4}" text-anchor="middle">${this.n(m.qty)}</text>`);
			parts.push(`<text class="lbl" x="${x + w / 2}" y="${H - 5}" text-anchor="middle">${IT_MONTHS[+mm - 1]}${+mm === 1 ? " " + yy.slice(2) : ""}</text>`);
		});
		this.months = months;
		return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${__("Продажі за 12 місяців")}">${parts.join("")}</svg>`;
	}

	wire_chart() {
		const $c = this.$charts.find(".it-chart");
		if (!this.data.monthly.some((m) => m.qty)) return;
		$c.html(this.chart_svg(this.data.monthly, Math.max(240, Math.round($c.width()))));
		const $tip = $(`<div class="it-tip" hidden></div>`).appendTo($c);
		$c.on("mouseenter", ".hit", (e) => {
			const i = +e.currentTarget.dataset.i;
			const m = this.months[i];
			const [yy, mm] = m.month.split("-");
			const box = $c[0].getBoundingClientRect();
			const r = e.currentTarget.getBoundingClientRect();
			$c.find(".bar").removeClass("hov");
			$c.find(`.bar[data-i="${i}"]`).addClass("hov");
			$tip.html(`<b>${IT_MONTHS[+mm - 1]} ${yy}</b> · ${this.n(m.qty)} ${this.esc(this.uom(this.data.uom))} · ${this.m(m.amount)}`)
				.css({ left: r.left - box.left + r.width / 2, top: 8 })
				.prop("hidden", false);
		});
		$c.on("mouseleave", () => {
			$tip.prop("hidden", true);
			$c.find(".bar").removeClass("hov");
		});
	}

	// ---------------------------------------------------------------- actions
	act(d) {
		const frm = this.frm;
		const c = this.data;
		if (d.act === "img") {
			this.img_i = +d.i;
			this.render();
		} else if (d.act === "upload") {
			new frappe.ui.FileUploader({
				doctype: "Item",
				docname: frm.doc.name,
				folder: "Home/Attachments",
				restrictions: { allowed_file_types: ["image/*"] },
				on_success: (file) => {
					const done = () => frm.reload_doc();
					if (!frm.doc.image) frappe.call(IT_API + "set_image", { item: frm.doc.name, file_url: file.file_url }).then(done);
					else {
						this.key = null;
						this.load();
					}
				},
			});
		} else if (d.act === "group") {
			frappe.route_options = { group: d.g };
			frappe.set_route("item-catalog");
		} else if (d.act === "new_item") {
			frappe.new_doc("Item", { parent_item: frm.doc.name });
		} else if (d.act === "new_group") {
			frappe.new_doc("Item", { parent_item: frm.doc.name, is_group: 1 });
		} else if (d.act === "copy") {
			frappe.utils.copy_to_clipboard(d.v);
		} else if (d.act === "doc") {
			frappe.set_route("Form", d.dt, d.dn);
		} else if (d.act === "report") {
			frappe.route_options = { item: frm.doc.name };
			frappe.set_route("query-report", "Stock Balance Report");
		} else if (d.act === "sell") new_doc_with_item("Customer Order", frm.doc.name);
		else if (d.act === "buy") new_doc_with_item("Supplier Order", frm.doc.name);
		else if (d.act === "price") new_doc_with_item("Price Setting", frm.doc.name);
		return c;
	}
}

// новий документ з рядком товару в першій табличній частині, де є поле «item»
function new_doc_with_item(doctype, item) {
	frappe.model.with_doctype(doctype, () => {
		const doc = frappe.model.get_new_doc(doctype);
		const table = frappe.get_meta(doctype).fields.find((f) => f.fieldtype === "Table" && frappe.meta.has_field(f.options, "item"));
		const go = () => frappe.set_route("Form", doctype, doc.name);
		if (!table) return go();
		frappe.model.with_doctype(table.options, () => {
			frappe.model.add_child(doc, table.options, table.fieldname).item = item;
			go();
		});
	});
}
