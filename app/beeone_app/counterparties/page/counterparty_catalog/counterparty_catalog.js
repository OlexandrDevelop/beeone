// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Контрагенти» — каталог: дерево груп, щільна таблиця (хто кому винен за взаєморозрахунками, бухоблік 36x/37x/63x/68x
// з розбіжністю, продажі й закупівлі, остання угода, контакти) і панель перегляду контрагента. Стилі — css/beeone_catalog.css.
// Клавіші: / — пошук, ↑↓ — рядок, Enter — відкрити, пробіл — панель, Esc — закрити.
const CC = "beeone_app.counterparties.page.counterparty_catalog.counterparty_catalog.";
const CC_STORE = "beeone_app.counterparty_catalog";

const CC_VIEWS = {
	overview: { label: "Огляд", cols: ["receivable", "payable", "sales_year", "purchases_year", "last_deal", "acc_balance"] },
	debts: { label: "Борги", cols: ["receivable", "payable", "balance", "acc_balance", "last_deal"] },
	sales: { label: "Продажі", cols: ["sales_30", "sales_year", "receivable", "last_deal"] },
	purchases: { label: "Закупівлі", cols: ["purchases_year", "payable", "last_deal"] },
	contacts: { label: "Контакти", cols: ["phone", "email", "tax_code", "responsible"] },
};
const CC_COLS = {
	receivable: { label: "Винні нам", band: "settle", money: 1, right: "customers", title: "Борг покупця і аванс, сплачений постачальнику" },
	payable: { label: "Ми винні", band: "settle", money: 1, right: "suppliers", title: "Борг постачальнику і аванс, отриманий від покупця" },
	balance: { label: "Сальдо", band: "settle", money: 1, title: "Винні нам мінус ми винні" },
	acc_balance: { label: "Сальдо", band: "ledger", money: 1, right: "ledger", title: "Дт − Кт рахунків розрахунків 36x, 37x, 63x, 68x" },
	sales_30: { label: "30 днів", band: "sales", money: 1, right: "sales" },
	sales_year: { label: "Продажі 12 міс.", band: "turn", money: 1, right: "sales" },
	purchases_year: { label: "Закупівлі 12 міс.", band: "turn", money: 1, right: "purchases" },
	last_deal: { label: "Остання угода", band: "turn", date: 1 },
	phone: { label: "Телефон", band: "contact", text: 1 },
	email: { label: "Email", band: "contact", text: 1 },
	tax_code: { label: "ЄДРПОУ / ІПН", band: "contact", text: 1 },
	responsible: { label: "Відповідальний", band: "contact", text: 1 },
};
const CC_BANDS = { settle: "Взаєморозрахунки", ledger: "Бухоблік", sales: "Продажі", turn: "Обороти", contact: "Контакти" };
const CC_FLAGS = [
	["customers", "Покупці"],
	["suppliers", "Постачальники"],
	["owes_us", "Винні нам"],
	["we_owe", "Ми винні"],
	["active", "Активні 90 днів"],
	["sleeping", "Сплячі"],
	["ledger_diff", "Розбіжність з бухобліком"],
	["no_code", "Без ЄДРПОУ"],
	["no_phone", "Без телефону"],
];
const CC_KINDS = { legal_entity: "Юрособа", individual: "Фізособа", sole_proprietor: "ФОП" };
const CC_CHUNK = 200;

frappe.pages["counterparty-catalog"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Контрагенти"), single_column: true });
	wrapper.counterparty_catalog = new CounterpartyCatalog(page);
};

frappe.pages["counterparty-catalog"].on_page_show = function (wrapper) {
	const cc = wrapper.counterparty_catalog;
	if (cc && cc.ready && frappe.route_options && "group" in frappe.route_options) {
		cc.select_group(frappe.route_options.group);
		frappe.route_options = null;
	}
};

class CounterpartyCatalog {
	constructor(page) {
		this.page = page;
		const saved = JSON.parse(localStorage.getItem(CC_STORE) || "{}");
		this.state = {
			group: saved.group || null,
			view: CC_VIEWS[saved.view] ? saved.view : "overview",
			flags: saved.flags || [],
			sort: saved.sort || "title",
			desc: !!saved.desc,
			search: "",
			preview: saved.preview !== false,
			open: saved.open || {},
		};
		this.rows = [];
		this.sel = null;
		this.O = beeone_app.overview;
		this.make();
		frappe.call(CC + "get_context").then((r) => this.init(r.message));
	}

	save() {
		const s = this.state;
		localStorage.setItem(CC_STORE, JSON.stringify({ group: s.group, view: s.view, flags: s.flags, sort: s.sort, desc: s.desc, preview: s.preview, open: s.open }));
	}

	make() {
		const $r = (this.$root = $(`<div class="ic">
			<div class="ic-bar">
				<div class="ic-crumbs"></div><span class="ic-sp"></span>
				<input class="ic-search" placeholder="${__("Пошук: назва, код, ЄДРПОУ, телефон, email…  ( / )")}">
				<div class="ic-seg ic-views"></div>
				<button class="ic-btn ic-refresh" title="${__("Оновити")}">⟳</button>
				<button class="ic-btn ic-pvt" title="${__("Панель перегляду (пробіл)")}">◨</button>
				<button class="ic-btn ic-classic" title="${__("Звичайний список з відборами, групова обробка")}">${__("Список")}</button>
				<button class="ic-btn ic-group">${__("Група")}</button>
				<button class="ic-btn pri ic-new">＋ ${__("Створити")}</button>
			</div>
			<div class="ic-fl"><span class="ic-flags"></span><span class="ic-sp"></span><span class="ic-count"></span></div>
			<div class="ic-body"><div class="ic-tree"></div><div class="ic-grid" tabindex="0"></div><div class="ic-pv"></div></div>
		</div>`).appendTo(this.page.body));
		this.$tree = $r.find(".ic-tree");
		this.$grid = $r.find(".ic-grid");
		this.$pv = $r.find(".ic-pv");
		$r.find(".ic-views").html(Object.entries(CC_VIEWS).map(([k, v]) => `<button data-v="${k}">${__(v.label)}</button>`).join(""));
		$r.find(".ic-flags").html(CC_FLAGS.map(([k, l]) => `<button class="ic-chip" data-f="${k}">${__(l)}<span class="n"></span></button>`).join(" "));
		$r.on("click", ".ic-views button", (e) => {
			this.state.view = e.currentTarget.dataset.v;
			this.save();
			this.render_grid();
		});
		$r.on("click", ".ic-chip", (e) => {
			const f = e.currentTarget.dataset.f;
			const flags = new Set(this.state.flags);
			flags.has(f) ? flags.delete(f) : flags.add(f);
			this.state.flags = [...flags];
			this.save();
			this.load();
		});
		$r.find(".ic-search").on(
			"input",
			frappe.utils.debounce((e) => {
				this.state.search = e.target.value.trim();
				this.load();
			}, 300)
		);
		$r.find(".ic-search").on("keydown", (e) => {
			if (e.key === "ArrowDown" || e.key === "Enter") {
				e.preventDefault();
				this.$grid.trigger("focus");
				if (!this.sel && this.rows.length) this.select(this.rows[0].name);
			} else if (e.key === "Escape") {
				e.target.value = "";
				this.state.search = "";
				this.load();
			}
		});
		$r.find(".ic-refresh").on("click", () => this.reload());
		$r.find(".ic-pvt").on("click", () => this.toggle_preview());
		$r.find(".ic-classic").on("click", () => frappe.set_route("List", "Counterparty"));
		$r.find(".ic-group").on("click", () => frappe.new_doc("Counterparty", { is_group: 1, parent_counterparty: this.state.group || undefined }));
		$r.find(".ic-new").on("click", () => frappe.new_doc("Counterparty", { parent_counterparty: this.state.group || undefined }));
		this.$tree.on("click", ".t", (e) => {
			const name = e.currentTarget.dataset.g || null;
			if ($(e.target).hasClass("ar") && name && this.children[name]) {
				this.state.open[name] = !this.state.open[name];
				this.save();
				this.render_tree();
				return;
			}
			this.select_group(name);
		});
		this.$grid.on("click", "th[data-s]", (e) => {
			const s = e.currentTarget.dataset.s;
			if (this.state.sort === s) this.state.desc = !this.state.desc;
			else Object.assign(this.state, { sort: s, desc: !["title", "code"].includes(s) });
			this.save();
			this.load();
		});
		this.$grid.on("click", "tbody tr[data-n]", (e) => this.select(e.currentTarget.dataset.n));
		this.$grid.on("dblclick", "tbody tr[data-n]", (e) => frappe.set_route("Form", "Counterparty", e.currentTarget.dataset.n));
		this.$grid.on("click", "a[href^='tel:'], a[href^='mailto:']", (e) => e.stopPropagation());
		this.$grid.on("scroll", () => {
			const g = this.$grid[0];
			if (this.shown < this.rows.length && g.scrollTop + g.clientHeight > g.scrollHeight - 300) this.render_more();
		});
		this.$grid.on("keydown", (e) => this.on_key(e));
		$(document).on("keydown.counterparty_catalog", (e) => {
			if (frappe.get_route_str() !== "counterparty-catalog") return;
			if (e.key === "/" && !$(e.target).is("input, textarea, select")) {
				e.preventDefault();
				$r.find(".ic-search").trigger("focus").trigger("select");
			}
		});
		this.$pv.on("click", "[data-act]", (e) => this.action(e.currentTarget.dataset));
	}

	init(ctx) {
		this.ctx = ctx;
		this.rights = ctx.rights;
		if (!this.rights.ledger) this.$root.find('.ic-chip[data-f="ledger_diff"]').remove();
		if (!this.rights.create) this.$root.find(".ic-new, .ic-group").remove();
		this.groups = {};
		this.children = {};
		for (const g of ctx.tree.groups) {
			this.groups[g.name] = g;
			(this.children[g.parent || ""] = this.children[g.parent || ""] || []).push(g);
		}
		const s = this.state;
		if (frappe.route_options && "group" in frappe.route_options) {
			s.group = frappe.route_options.group;
			frappe.route_options = null;
		}
		if (s.group && !this.groups[s.group]) s.group = null;
		for (let p = s.group && this.groups[s.group].parent; p; p = this.groups[p] && this.groups[p].parent) s.open[p] = true;
		this.ready = true;
		this.render_tree();
		this.load();
	}

	select_group(name) {
		this.state.group = name && this.groups[name] ? name : null;
		for (let p = this.state.group && this.groups[this.state.group].parent; p; p = this.groups[p] && this.groups[p].parent) this.state.open[p] = true;
		if (this.state.group && this.children[this.state.group]) this.state.open[this.state.group] = true;
		this.save();
		this.render_tree();
		this.load();
	}

	render_tree() {
		const s = this.state;
		const esc = this.O.esc;
		const out = [
			`<div class="t ${s.group ? "" : "on"}" data-g="" style="--l:0"><span class="ar"></span><span class="nm">${__("Усі контрагенти")}</span><span class="c">${this.O.n(this.ctx.tree.count)}</span></div>`,
		];
		const walk = (parent, level) => {
			for (const g of this.children[parent] || []) {
				const kids = this.children[g.name];
				const open = !!s.open[g.name];
				out.push(
					`<div class="t ${s.group === g.name ? "on" : ""}" data-g="${esc(g.name)}" style="--l:${level}" title="${esc(g.title)}"><span class="ar">${
						kids ? (open ? "▾" : "▸") : ""
					}</span><span class="nm">${esc(g.title)}</span><span class="c">${g.count ? this.O.n(g.count) : ""}</span></div>`
				);
				if (kids && open) walk(g.name, level + 1);
			}
		};
		walk("", 0);
		this.$tree.html(out.join(""));
		const path = [];
		for (let p = s.group; p && this.groups[p]; p = this.groups[p].parent) path.unshift(this.groups[p].title);
		this.$root
			.find(".ic-crumbs")
			.html(path.length ? path.map((t, i) => (i === path.length - 1 ? `<b>${esc(t)}</b>` : esc(t))).join(" › ") : `<b>${__("Усі контрагенти")}</b>`);
	}

	params() {
		const s = this.state;
		return { group: s.group, search: s.search, flags: s.flags, sort: s.sort, desc: s.desc ? 1 : 0 };
	}

	load() {
		const seq = (this.seq = (this.seq || 0) + 1);
		this.$root.find(".ic-chip").each((_i, el) => $(el).toggleClass("on", this.state.flags.includes(el.dataset.f)));
		this.$root.find(".ic-count").text(__("Завантаження…"));
		const params = this.params();
		if (this.refresh_next) params.refresh = 1;
		this.refresh_next = false;
		frappe.call({ method: CC + "get_rows", args: { params } }).then((r) => {
			if (seq !== this.seq) return;
			this.rows = r.message.rows;
			this.totals = r.message.totals;
			this.rights = r.message.rights;
			if (!this.rows.some((x) => x.name === this.sel)) this.sel = this.rows.length ? this.rows[0].name : null;
			this.render_grid();
			this.render_preview();
		});
	}

	reload() {
		// «Оновити» перераховує спільну копію показників (інакше список бере копію не старшу за хвилину)
		this.refresh_next = true;
		frappe.call(CC + "get_context").then((r) => this.init(r.message));
	}

	columns() {
		return CC_VIEWS[this.state.view].cols.filter((c) => !CC_COLS[c].right || this.rights[CC_COLS[c].right]);
	}

	render_grid() {
		const s = this.state;
		const O = this.O;
		this.$root.find(".ic-views button").each((_i, el) => $(el).toggleClass("on", el.dataset.v === s.view));
		const t = this.totals || { count: 0 };
		this.$root.find(".ic-count").text(`${O.n(t.count)} ${__("контрагентів")}${s.group ? " · " + __("з підгрупами") : ""}`);
		this.$root.find('.ic-chip[data-f="ledger_diff"] .n').text(t.ledger_diff && !s.flags.includes("ledger_diff") ? t.ledger_diff : "");
		const cols = (this.cols = this.columns());
		const bands = [];
		cols.forEach((c) => {
			const b = CC_COLS[c].band;
			if (bands.length && bands[bands.length - 1].b === b) bands[bands.length - 1].n++;
			else bands.push({ b, n: 1 });
		});
		this.starts = new Set(cols.filter((c, i) => i === 0 || CC_COLS[cols[i - 1]].band !== CC_COLS[c].band));
		const arrow = (k) => (s.sort === k ? (s.desc ? " ↓" : " ↑") : "");
		const sortable = (c) => !CC_COLS[c].text;
		const head =
			`<thead><tr><th class="band" colspan="3"></th>${bands.map((b) => `<th class="band bl" colspan="${b.n}">${__(CC_BANDS[b.b])}</th>`).join("")}</tr>` +
			`<tr class="h2"><th style="padding-left:10px;cursor:default"></th>` +
			`<th data-s="title" class="${s.sort === "title" ? "sorted" : ""}">${__("Найменування")} <span class="z">· ${__("ЄДРПОУ")}</span>${arrow("title")}</th>` +
			`<th data-s="code" class="${s.sort === "code" ? "sorted" : ""}">${__("Код")}${arrow("code")}</th>` +
			cols
				.map((c) => {
					const d = CC_COLS[c];
					const cls = `${d.text ? "" : "r"} ${this.starts.has(c) ? "bl" : ""} ${s.sort === c ? "sorted" : ""}`;
					return sortable(c)
						? `<th data-s="${c}" class="${cls}" title="${__(d.title || "")}">${__(d.label)}${arrow(c)}</th>`
						: `<th class="${cls}" style="cursor:default">${__(d.label)}</th>`;
				})
				.join("") +
			`</tr></thead>`;
		const foot =
			`<tfoot><tr><td></td><td>${__("Разом")}: ${O.n(t.count)}</td><td></td>` +
			cols
				.map((c) => {
					const d = CC_COLS[c];
					const v = d.money ? t[c] : null;
					return `<td class="r num ${this.starts.has(c) ? "bl" : ""}">${v == null ? "" : O.m(v)}</td>`;
				})
				.join("") +
			`</tr></tfoot>`;
		const empty = this.rows.length
			? ""
			: `<tr><td colspan="${3 + cols.length}"><div class="ic-empty">${
					s.search || s.flags.length ? __("Нічого не знайдено за пошуком і відборами") : __("У групі немає контрагентів")
			  }</div></td></tr>`;
		this.$grid.html(`<table>${head}<tbody>${empty}</tbody>${foot}</table>`);
		this.$tbody = this.$grid.find("tbody");
		this.shown = 0;
		this.render_more();
		this.$grid[0].scrollTop = 0;
	}

	render_more() {
		const part = this.rows.slice(this.shown, this.shown + CC_CHUNK);
		this.shown += part.length;
		this.$tbody.append(part.map((r) => this.row_html(r)).join(""));
	}

	roles(r) {
		const out = [];
		if (r.is_customer) out.push(`<span class="cc-role c" title="${__("Покупець")}">${__("П")}</span>`);
		if (r.is_supplier) out.push(`<span class="cc-role s" title="${__("Постачальник")}">${__("Пс")}</span>`);
		if (r.is_other) out.push(`<span class="cc-role o" title="${__("Інший")}">${__("І")}</span>`);
		return out.join("");
	}

	row_html(r) {
		const O = this.O;
		const esc = O.esc;
		const cells = this.cols
			.map((c) => {
				const d = CC_COLS[c];
				const v = r[c];
				let cls = "num";
				let txt;
				if (d.money) {
					if (v == null) {
						txt = "—";
						cls += " z";
					} else if (Math.abs(v) < 0.005) {
						txt = "—";
						cls += " z";
					} else {
						txt = O.m(v);
						if (c === "receivable") cls += " free";
						else if (c === "payable") cls += " rs";
						else if (c === "balance" || c === "acc_balance") cls += v < 0 ? " rs" : " free";
					}
					if (c === "acc_balance" && r.ledger_diff)
						txt += `<span class="diff" title="${__("Не збігається з взаєморозрахунками")}: ${O.m(r.balance)}"></span>`;
				} else if (d.date) {
					txt = v ? O.d(v) : "—";
					cls += v ? (r.active ? "" : " low") : " z";
				} else if (c === "phone") {
					txt = v ? `<a href="tel:${esc(v.replace(/[^+\d]/g, ""))}">${esc(v)}</a>` : "—";
					cls = v ? "" : "z";
				} else if (c === "email") {
					txt = v ? `<a href="mailto:${esc(v)}">${esc(v)}</a>` : "—";
					cls = v ? "" : "z";
				} else {
					txt = v ? esc(v) : "—";
					cls = v ? "" : "z";
				}
				return `<td class="${d.text ? "" : "r"} ${cls} ${this.starts.has(c) ? "bl" : ""}">${txt}</td>`;
			})
			.join("");
		return (
			`<tr data-n="${esc(r.name)}" class="${r.name === this.sel ? "sel" : ""} ${r.marked ? "dis" : ""}">` +
			`<td class="img"><span class="ic-th cc-av k-${esc(r.kind || "")}">${esc(O.initials(r.title))}</span></td>` +
			`<td class="name" title="${esc(r.title)}"><span class="nmv">${esc(r.title)}</span>${this.roles(r)}${r.tax_code ? `<span class="art">${esc(r.tax_code)}</span>` : ""}</td>` +
			`<td class="code num">${esc(r.code || "")}</td>${cells}</tr>`
		);
	}

	select(name, scroll) {
		if (!name) return;
		this.sel = name;
		this.$tbody.find("tr.sel").removeClass("sel");
		const $tr = this.$tbody.find(`tr[data-n="${CSS.escape(name)}"]`).addClass("sel");
		if (scroll && $tr.length) $tr[0].scrollIntoView({ block: "nearest" });
		this.render_preview();
	}

	on_key(e) {
		const i = this.rows.findIndex((r) => r.name === this.sel);
		if (e.key === "ArrowDown" || e.key === "ArrowUp") {
			e.preventDefault();
			const j = Math.max(0, Math.min(this.rows.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)));
			while (j >= this.shown) this.render_more();
			this.select(this.rows[j] && this.rows[j].name, true);
		} else if (e.key === "Enter" && this.sel) frappe.set_route("Form", "Counterparty", this.sel);
		else if (e.key === " ") {
			e.preventDefault();
			this.toggle_preview();
		} else if (e.key === "Escape" && this.state.preview) this.toggle_preview();
	}

	toggle_preview() {
		this.state.preview = !this.state.preview;
		this.save();
		this.render_preview();
	}

	render_preview() {
		this.$pv.toggleClass("off", !this.state.preview);
		if (!this.state.preview) return;
		if (!this.sel) return this.$pv.html(`<div class="ic-empty">${__("Виберіть контрагента")}</div>`);
		const name = this.sel;
		clearTimeout(this.pv_timer);
		this.pv_timer = setTimeout(() => {
			frappe.call({ method: CC + "get_card", args: { counterparty: name } }).then((r) => {
				if (this.sel === name) this.card_html(r.message);
			});
		}, 120);
	}

	card_html(c) {
		const O = this.O;
		const esc = O.esc;
		this.card = c;
		const codes = [c.code, c.edrpou && `${__("ЄДРПОУ")} ${c.edrpou}`, c.itn && `${__("ІПН")} ${c.itn}`, CC_KINDS[c.kind] && __(CC_KINDS[c.kind])].filter(Boolean).map(esc).join(" · ");
		const contact = [
			c.phone ? `<a href="tel:${esc(c.phone.replace(/[^+\d]/g, ""))}">☎ ${esc(c.phone)}</a>` : "",
			c.email ? `<a href="mailto:${esc(c.email)}">✉ ${esc(c.email)}</a>` : "",
			c.address ? `<span>⌂ ${esc(c.address)}</span>` : "",
			c.responsible ? `<span>👤 ${esc(c.responsible)}</span>` : "",
		]
			.filter(Boolean)
			.join("");
		const bal = (v) => (Math.abs(v || 0) < 0.005 ? `<span class="z">—</span>` : O.m(v));
		const tiles = `<div class="cc-tiles">
			<div class="cc-tile"><div class="l">${__("Винні нам")}</div><div class="v free">${bal(c.receivable)}</div></div>
			<div class="cc-tile"><div class="l">${__("Ми винні")}</div><div class="v rs">${bal(c.payable)}</div></div>
		</div>`;
		const limit = c.credit_limit
			? (() => {
					const used = Math.max(0, c.receivable);
					const pct = Math.min(100, (used / c.credit_limit) * 100);
					return `<div class="ic-note" style="margin-top:6px">${__("Кредитний ліміт")} ${O.m(c.credit_limit)} · ${__("використано")} ${Math.round(pct)}%</div>
						<div class="ic-sbar"><i style="width:${pct}%;background:${pct >= 100 ? "var(--bo-state-error,#dc2626)" : pct > 80 ? "var(--bo-state-warn,#d97706)" : "var(--bo-state-success,#16a34a)"}"></i></div>`;
			  })()
			: "";
		const ledger = c.rights.ledger
			? `<div class="ic-sec"><h4>${__("Бухоблік")}</h4><div class="ic-kv2 num">${
					c.accounting.map((a) => `<span>${esc(a.account)}</span><span class="r">${O.m(a.balance)}</span>`).join("") ||
					`<span class="z">${__("Немає сальдо на рахунках розрахунків")}</span><span></span>`
			  }</div>${
					Math.abs((c.acc_balance || 0) - c.balance) > 0.01
						? `<div class="ic-alert">${__("Бухоблік")} ${O.m(c.acc_balance)} ≠ ${__("взаєморозрахунки")} ${O.m(c.balance)}</div>`
						: ""
			  }</div>`
			: "";
		const contracts = c.contracts.length
			? `<div class="ic-sec"><h4>${__("Договори")}</h4><div class="ic-kv2 num">${c.contracts
					.map(
						(k) =>
							`<a data-act="doc" data-dt="Counterparty Contract" data-dn="${esc(k.name)}" style="${k.expired ? "text-decoration:line-through" : ""}">${esc(k.contract_name || k.name)}${
								k.payment_term_days ? ` <span class="z">· ${k.payment_term_days} ${__("дн.")}</span>` : ""
							}</a><span class="r ${k.balance < 0 ? "rs" : ""}">${bal(k.balance)}</span>`
					)
					.join("")}</div></div>`
			: "";
		const contacts = c.contacts.length
			? `<div class="ic-sec"><h4>${__("Контактні особи")}</h4><div class="ic-kv2">${c.contacts
					.map(
						(p) =>
							`<a data-act="doc" data-dt="Contact Person" data-dn="${esc(p.name)}">${p.is_main ? "★ " : ""}${esc(p.contact_name)}${p.position ? ` <span class="z">· ${esc(p.position)}</span>` : ""}</a><span class="r">${
								p.main_phone ? `<a href="tel:${esc(p.main_phone.replace(/[^+\d]/g, ""))}">${esc(p.main_phone)}</a>` : ""
							}</span>`
					)
					.join("")}</div></div>`
			: "";
		const docs = c.documents.length
			? `<div class="ic-sec"><h4>${__("Останні документи")}</h4><div class="ic-kv2 num">${c.documents
					.slice(0, 6)
					.map(
						(d) =>
							`<a data-act="doc" data-dt="${esc(d.doctype)}" data-dn="${esc(d.name)}"><span class="z">${O.d(d.date)}</span> ${esc(__(d.doctype))}</a><span class="r ${d.amount < 0 ? "rs" : ""}">${O.m(
								Math.abs(d.amount)
							)}</span>`
					)
					.join("")}</div></div>`
			: "";
		const turn = `<div class="ic-sec"><h4>${__("Обороти")}</h4><div class="ic-kv2 num">
			${c.sales_year != null ? `<span>${__("Продажі за 12 міс.")}</span><span class="r">${O.m(c.sales_year)}</span>` : ""}
			${c.sales_30 != null ? `<span>${__("Продажі за 30 днів")}</span><span class="r">${O.m(c.sales_30)}</span>` : ""}
			${c.purchases_year != null ? `<span>${__("Закупівлі за 12 міс.")}</span><span class="r">${O.m(c.purchases_year)}</span>` : ""}
			<span>${__("Остання угода")}</span><span class="r">${c.last_deal ? O.d(c.last_deal) : "—"}</span>
		</div></div>`;
		this.$pv.html(
			`<div class="cc-head"><button class="ic-btn sm x" data-act="close" title="${__("Закрити панель (Esc)")}">✕</button>
				<span class="cc-big k-${esc(c.kind || "")}">${esc(O.initials(c.title))}</span>
				<div class="n">${esc(c.title)}</div>${c.full_name ? `<div class="m">${esc(c.full_name)}</div>` : ""}
				<div class="m">${codes}</div><div class="cc-roles">${this.roles({ is_customer: c.roles.customer, is_supplier: c.roles.supplier, is_other: c.roles.other })}</div>
				${contact ? `<div class="cc-contact">${contact}</div>` : ""}
			</div>` +
				`<div class="ic-sec">${tiles}${limit}</div>` +
				contracts +
				ledger +
				turn +
				contacts +
				docs +
				`<div class="ic-acts">
					<button class="ic-btn sm" data-act="open">${__("Відкрити")}</button>
					${c.roles.customer ? `<button class="ic-btn sm" data-act="new" data-dt="Customer Order">${__("Замовлення покупця")}</button>` : ""}
					${c.roles.supplier ? `<button class="ic-btn sm" data-act="new" data-dt="Supplier Order">${__("Замовлення постачальнику")}</button>` : ""}
					<button class="ic-btn sm" data-act="dossier">${__("Досьє")}</button>
				</div>`
		);
	}

	action(d) {
		const c = this.card;
		if (!c) return;
		if (d.act === "close") this.toggle_preview();
		else if (d.act === "open") frappe.set_route("Form", "Counterparty", c.name);
		else if (d.act === "doc") frappe.set_route("Form", d.dt, d.dn);
		else if (d.act === "new") frappe.new_doc(d.dt, { counterparty: c.name });
		else if (d.act === "dossier") frappe.set_route("query-report", "Counterparty Dossier", { counterparty: c.name });
	}
}
