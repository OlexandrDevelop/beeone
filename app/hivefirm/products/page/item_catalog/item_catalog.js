// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Номенклатура» — каталог товарів: дерево груп, щільна таблиця із залишками, резервами, ціною, націнкою і бухобліком,
// панель перегляду товару (фото, склади, резерви, ціни, рахунки, продажі). Без ID, «Статусу» і «Це група»:
// вимкнені закреслені, групи лише в дереві. Клавіші: / — пошук, ↑↓ — рядок, Enter — відкрити, пробіл — панель, Esc — закрити.
const IC = "hivefirm.products.page.item_catalog.item_catalog.";
const IC_STORE = "hivefirm.item_catalog";

const IC_VIEWS = {
	overview: { label: "Огляд", cols: ["free", "reserve", "total", "expected", "price", "markup", "acc_qty", "acc_amount"] },
	stock: { label: "Склад", cols: ["free", "reserve", "total", "expected", "min_stock", "cover_days", "acc_qty"] },
	sales: { label: "Продаж", cols: ["free", "reserve", "price", "markup", "sold", "cover_days"] },
	purchase: { label: "Закупівля", cols: ["free", "expected", "min_stock", "sold", "cover_days", "price"] },
	ledger: { label: "Бухоблік", cols: ["total", "acc_qty", "acc_amount", "unit_cost"] },
};
// band — група заголовка; right — кому видно (rights.*)
const IC_COLS = {
	free: { label: "Вільно", band: "stock", title: "Залишок мінус резерв" },
	reserve: { label: "Резерв", band: "stock", title: "Зарезервовано під замовлення покупців" },
	total: { label: "Всього", band: "stock", title: "Фактичний залишок на складах" },
	expected: { label: "Очік.", band: "stock", title: "Очікується від постачальників за замовленнями" },
	min_stock: { label: "Мін.", band: "stock", title: "Мінімальний залишок" },
	cover_days: { label: "Днів", band: "sales", title: "На скільки днів вистачить вільного залишку за продажами 30 днів" },
	sold: { label: "Продано", band: "sales", title: "Продано за 30 днів" },
	price: { label: "Ціна", band: "price" },
	markup: { label: "Нац.", band: "price", right: "cost", title: "Націнка до собівартості з бухобліку" },
	acc_qty: { label: "К-сть", band: "ledger", right: "ledger", title: "Кількість на рахунках запасів (201, 22, 26, 281, …)" },
	acc_amount: { label: "Сума", band: "ledger", right: "ledger" },
	unit_cost: { label: "Собів. од.", band: "ledger", right: "cost" },
};
const IC_BANDS = { stock: "Оперативний залишок", sales: "Продажі 30 днів", price: "Ціна", ledger: "Бухоблік" };
const IC_FLAGS = [
	["in_stock", "В наявності"],
	["below_min", "Нижче мінімуму"],
	["has_reserve", "Є резерв"],
	["expected", "Очікується"],
	["ledger_diff", "Розбіжність з бухобліком"],
	["no_price", "Без ціни"],
	["no_image", "Без фото"],
];
const IC_CHUNK = 200;

const IC_CSS = `
.ic { display: flex; flex-direction: column; height: calc(100vh - 118px); min-height: 420px; font-size: 13px; color: var(--bo-text, var(--text-color));
	border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px; overflow: hidden; background: var(--bo-surface, #fff); }
.ic .num { font-variant-numeric: tabular-nums; }
.ic-bar, .ic-fl { display: flex; align-items: center; gap: 6px; padding: 7px 10px; border-bottom: 1px solid var(--bo-border, var(--border-color)); flex: none; }
.ic-fl { padding: 5px 10px; font-size: 12px; flex-wrap: wrap; row-gap: 4px; }
.ic-crumbs { color: var(--bo-text-2, var(--text-muted)); font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
.ic-crumbs b { color: var(--bo-text, var(--text-color)); font-weight: 600; }
.ic-sp { flex: 1; }
.ic-search { width: 330px; height: 30px; border: 1px solid var(--bo-ctl-line, var(--border-color)); border-radius: 7px; padding: 0 10px; font: inherit;
	background: var(--bo-surface, #fff); color: inherit; }
.ic-search:focus { outline: none; border-color: var(--bo-accent, var(--primary)); }
.ic-btn { height: 30px; border: 1px solid var(--bo-ctl-line, var(--border-color)); background: var(--bo-surface, #fff); border-radius: 7px; padding: 0 10px;
	font: inherit; display: inline-flex; align-items: center; gap: 6px; cursor: pointer; white-space: nowrap; color: inherit; }
.ic-btn:hover { border-color: var(--bo-ctl-line-hover, var(--bo-accent, var(--primary))); }
.ic-btn.pri { background: var(--bo-text, #111827); color: var(--bo-surface, #fff); border-color: var(--bo-text, #111827); }
.ic-btn.sm { height: 26px; font-size: 12px; padding: 0 8px; }
.ic-seg { display: inline-flex; border: 1px solid var(--bo-ctl-line, var(--border-color)); border-radius: 7px; overflow: hidden; height: 30px; }
.ic-seg button { border: 0; border-right: 1px solid var(--bo-ctl-line, var(--border-color)); background: none; padding: 0 10px; font: inherit;
	color: var(--bo-text-2, var(--text-muted)); cursor: pointer; }
.ic-seg button:last-child { border-right: 0; }
.ic-seg button.on { background: var(--bo-accent-soft, #eef3ff); color: var(--bo-accent, var(--primary)); font-weight: 600; }
.ic-sel { height: 24px; border: 1px solid #c9d8ff; border-radius: 12px; padding: 0 8px; font: inherit; background: var(--bo-accent-soft, #eef3ff);
	color: var(--bo-accent, var(--primary)); max-width: 200px; cursor: pointer; }
.ic-date { height: 24px; border: 1px solid var(--bo-ctl-line, var(--border-color)); border-radius: 12px; padding: 0 8px; font: inherit; background: none; color: inherit; }
.ic-lbl { color: var(--bo-text-2, var(--text-muted)); margin-left: 4px; }
.ic-chip { height: 24px; border: 1px solid var(--bo-ctl-line, var(--border-color)); border-radius: 12px; padding: 0 9px; display: inline-flex;
	align-items: center; background: none; color: inherit; cursor: pointer; font: inherit; }
.ic-chip.on { background: var(--bo-accent-soft, #eef3ff); border-color: #c9d8ff; color: var(--bo-accent, var(--primary)); }
.ic-chip .n { margin-left: 5px; color: var(--bo-state-error, #dc2626); font-weight: 600; }
.ic-count { color: var(--bo-text-2, var(--text-muted)); white-space: nowrap; }
.ic-body { flex: 1; display: flex; min-height: 0; }
.ic-tree { width: 230px; border-right: 1px solid var(--bo-border, var(--border-color)); overflow: auto; padding: 4px 0; flex: none; font-size: 12.5px; }
.ic-tree .t { padding: 3px 8px 3px calc(6px + var(--l) * 13px); display: flex; gap: 4px; align-items: center; white-space: nowrap; cursor: pointer; }
.ic-tree .t:hover { background: var(--bo-surface-2, #f5f6f8); }
.ic-tree .t.on { background: var(--bo-accent-soft, #eef3ff); color: var(--bo-accent, var(--primary)); font-weight: 600; }
.ic-tree .t .nm { overflow: hidden; text-overflow: ellipsis; }
.ic-tree .t .c { margin-left: auto; padding-left: 6px; color: var(--bo-text-3, #a9b0bb); font-size: 11px; font-weight: 400; }
.ic-tree .t .ar { width: 12px; flex: none; color: var(--bo-text-3, #a9b0bb); font-size: 9px; text-align: center; }
.ic-grid { flex: 1; overflow: auto; min-width: 0; outline: none; }
.ic-grid table { border-collapse: separate; border-spacing: 0; width: 100%; }
.ic-grid th { position: sticky; top: 0; background: var(--bo-th-band, #fafbfc); z-index: 2; font-weight: 500; color: var(--bo-th-text, var(--text-muted));
	font-size: 11.5px; text-align: left; padding: 0 8px; height: 28px; border-bottom: 1px solid var(--bo-th-line, var(--border-color)); white-space: nowrap;
	cursor: pointer; user-select: none; }
.ic-grid th.band { height: 18px; font-size: 10px; text-transform: uppercase; letter-spacing: .04em; color: var(--bo-text-3, #a9b0bb); border-bottom: 0;
	text-align: center; cursor: default; }
.ic-grid tr.h2 th { top: 18px; }
.ic-grid th.sorted { color: var(--bo-accent, var(--primary)); }
.ic-grid .r { text-align: right; }
.ic-grid .bl { border-left: 1px solid var(--bo-row-line, #eceef2); }
.ic-grid td { height: 32px; padding: 0 8px; border-bottom: 1px solid var(--bo-row-line, #eceef2); white-space: nowrap; }
.ic-grid tbody tr { cursor: default; }
.ic-grid tbody tr:hover td { background: var(--bo-surface-2, #fafbff); }
.ic-grid tbody tr.sel td { background: color-mix(in srgb, var(--bo-accent, #2f54eb) 11%, var(--bo-surface, #fff)); }
.ic-grid td.img { width: 34px; padding: 0 2px 0 10px; }
.ic-th { width: 26px; height: 26px; border-radius: 5px; display: block; object-fit: cover; background: var(--bo-surface-2, #eef0f3);
	color: var(--bo-text-3, #a9b0bb); font-size: 10px; font-weight: 600; line-height: 26px; text-align: center; overflow: hidden; }
.ic-grid td.name { max-width: 0; width: 100%; min-width: 220px; overflow: hidden; text-overflow: ellipsis; }
.ic-grid .art { color: var(--bo-text-3, #a9b0bb); font-size: 11.5px; margin-left: 6px; }
.ic-grid tr.dis .nmv { color: var(--bo-text-3, #a9b0bb); text-decoration: line-through; }
.ic-grid .code { color: var(--bo-text-2, var(--text-muted)); font-size: 12px; }
.ic-grid .u { color: var(--bo-text-2, var(--text-muted)); font-size: 12px; }
.ic .z { color: var(--bo-text-3, #b8bec8); }
.ic .free { font-weight: 600; }
.ic .rs { color: var(--bo-state-warn, #d97706); }
.ic .neg { color: var(--bo-state-error, #dc2626); font-weight: 600; }
.ic .low { color: var(--bo-state-warn, #d97706); font-weight: 600; }
.ic .inc { color: var(--bo-accent, var(--primary)); }
.ic .mk { color: var(--bo-text-2, var(--text-muted)); font-size: 11.5px; }
.ic .mk.lo { color: var(--bo-state-error, #dc2626); }
.ic .diff { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: var(--bo-state-error, #dc2626); margin-left: 5px; vertical-align: 1px; }
.ic-grid tfoot td { position: sticky; bottom: 0; background: var(--bo-th-band, #fafbfc); border-top: 1px solid var(--bo-th-line, var(--border-color));
	font-weight: 600; height: 28px; z-index: 1; }
.ic-empty { padding: 40px; text-align: center; color: var(--bo-text-2, var(--text-muted)); }
.ic-pv { width: 350px; border-left: 1px solid var(--bo-border, var(--border-color)); overflow: auto; flex: none; }
.ic-pv.off { display: none; }
.ic-hero { height: 190px; background: var(--bo-surface-2, #eef1f5); display: flex; align-items: center; justify-content: center; position: relative; }
.ic-hero img { max-width: 100%; max-height: 100%; object-fit: contain; }
.ic-hero .ph { color: var(--bo-text-3, #a9b0bb); font-size: 34px; font-weight: 600; }
.ic-hero .up { position: absolute; right: 8px; top: 8px; }
.ic-hero .x { position: absolute; left: 8px; top: 8px; }
.ic-dots { position: absolute; bottom: 8px; display: flex; gap: 5px; }
.ic-dots img { width: 32px; height: 32px; border-radius: 5px; object-fit: cover; border: 2px solid transparent; cursor: pointer; background: #fff; }
.ic-dots img.on { border-color: var(--bo-accent, var(--primary)); }
.ic-hd { padding: 10px 14px 8px; }
.ic-hd .n { font-weight: 600; font-size: 14px; line-height: 1.3; }
.ic-hd .m { color: var(--bo-text-2, var(--text-muted)); font-size: 12px; margin-top: 3px; }
.ic-sec { padding: 9px 14px; border-top: 1px solid var(--bo-row-line, #eceef2); }
.ic-sec h4 { margin: 0 0 6px; font-size: 10.5px; text-transform: uppercase; letter-spacing: .05em; color: var(--bo-text-3, #a9b0bb); font-weight: 600;
	display: flex; }
.ic-sec h4 a { margin-left: auto; color: var(--bo-accent, var(--primary)); text-transform: none; letter-spacing: 0; font-weight: 500; cursor: pointer; }
.ic-kv { display: grid; grid-template-columns: 1fr auto auto auto; gap: 3px 12px; font-size: 12px; }
.ic-kv2 { display: grid; grid-template-columns: 1fr auto; gap: 3px 12px; font-size: 12px; }
.ic-kv .h { color: var(--bo-text-3, #a9b0bb); font-size: 11px; }
.ic-kv .r, .ic-kv2 .r { text-align: right; }
.ic-kv2 a { cursor: pointer; }
.ic-sbar { height: 6px; border-radius: 3px; background: var(--bo-surface-2, #edf0f4); overflow: hidden; display: flex; margin: 6px 0 3px; }
.ic-sbar i { display: block; height: 100%; }
.ic-note { font-size: 11px; color: var(--bo-text-2, var(--text-muted)); }
.ic-alert { background: #fff4f4; border: 1px solid #fbd5d5; color: #9b1c1c; border-radius: 6px; padding: 5px 8px; font-size: 12px; margin-top: 6px; }
.ic-acts { display: flex; gap: 6px; padding: 10px 14px 14px; flex-wrap: wrap; border-top: 1px solid var(--bo-row-line, #eceef2); }
.ic-pop { position: fixed; z-index: 1050; width: 220px; height: 220px; border-radius: 8px; background: #fff; box-shadow: 0 6px 24px rgba(0,0,0,.18);
	pointer-events: none; display: flex; align-items: center; justify-content: center; overflow: hidden; }
.ic-pop img { max-width: 100%; max-height: 100%; object-fit: contain; }
`;

frappe.pages["item-catalog"].on_page_load = function (wrapper) {
	frappe.dom.set_style(IC_CSS, "item-catalog");
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Номенклатура"), single_column: true });
	wrapper.item_catalog = new ItemCatalog(page);
};

frappe.pages["item-catalog"].on_page_show = function (wrapper) {
	const ic = wrapper.item_catalog;
	if (ic && ic.ready && frappe.route_options && frappe.route_options.group) {
		ic.select_group(frappe.route_options.group);
		frappe.route_options = null;
	}
};

class ItemCatalog {
	constructor(page) {
		this.page = page;
		const saved = JSON.parse(localStorage.getItem(IC_STORE) || "{}");
		this.state = {
			group: saved.group || null,
			view: IC_VIEWS[saved.view] ? saved.view : "overview",
			warehouse: saved.warehouse || "",
			price: saved.price || null,
			date: "",
			flags: saved.flags || [],
			sort: saved.sort || "title",
			desc: !!saved.desc,
			search: "",
			preview: saved.preview !== false,
			open: saved.open || {},
		};
		this.rows = [];
		this.shown = 0;
		this.sel = null;
		this.fmt0 = new Intl.NumberFormat("uk-UA", { maximumFractionDigits: 3 });
		this.fmt2 = new Intl.NumberFormat("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
		this.make();
		frappe.call(IC + "get_context").then((r) => this.init(r.message));
	}

	save() {
		const s = this.state;
		localStorage.setItem(
			IC_STORE,
			JSON.stringify({ group: s.group, view: s.view, warehouse: s.warehouse, price: s.price, flags: s.flags, sort: s.sort, desc: s.desc, preview: s.preview, open: s.open })
		);
	}

	make() {
		const $r = (this.$root = $(`<div class="ic">
			<div class="ic-bar">
				<div class="ic-crumbs"></div><span class="ic-sp"></span>
				<input class="ic-search" placeholder="${__("Пошук: назва, код, артикул, штрихкод…  ( / )")}">
				<div class="ic-seg ic-views"></div>
				<button class="ic-btn ic-refresh" title="${__("Оновити")}">⟳</button>
				<button class="ic-btn ic-pvt" title="${__("Панель перегляду (пробіл)")}">◨</button>
				<button class="ic-btn ic-classic" title="${__("Звичайний список з відборами, групова обробка")}">${__("Список")}</button>
				<button class="ic-btn ic-group">${__("Група")}</button>
				<button class="ic-btn pri ic-new">＋ ${__("Створити")}</button>
			</div>
			<div class="ic-fl">
				<span class="ic-lbl">${__("Склад")}:</span><select class="ic-sel ic-wh"></select>
				<span class="ic-lbl">${__("Ціна")}:</span><select class="ic-sel ic-price"></select>
				<span class="ic-lbl">${__("На дату")}:</span><input type="date" class="ic-date">
				<span style="width:8px"></span><span class="ic-flags"></span>
				<span class="ic-sp"></span><span class="ic-count"></span>
			</div>
			<div class="ic-body">
				<div class="ic-tree"></div>
				<div class="ic-grid" tabindex="0"></div>
				<div class="ic-pv"></div>
			</div>
		</div>`).appendTo(this.page.body));
		this.$tree = $r.find(".ic-tree");
		this.$grid = $r.find(".ic-grid");
		this.$pv = $r.find(".ic-pv");
		this.$pop = $(`<div class="ic-pop" style="display:none"></div>`).appendTo(document.body);

		$r.find(".ic-views").html(
			Object.entries(IC_VIEWS).map(([k, v]) => `<button data-v="${k}">${__(v.label)}</button>`).join("")
		);
		$r.find(".ic-flags").html(
			IC_FLAGS.map(([k, l]) => `<button class="ic-chip" data-f="${k}">${__(l)}<span class="n"></span></button>`).join(" ")
		);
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
		$r.find(".ic-wh").on("change", (e) => this.set_param("warehouse", e.target.value));
		$r.find(".ic-price").on("change", (e) => this.set_param("price", e.target.value));
		$r.find(".ic-date").on("change", (e) => this.set_param("date", e.target.value));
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
		$r.find(".ic-classic").on("click", () => frappe.set_route("List", "Item"));
		$r.find(".ic-group").on("click", () => frappe.new_doc("Item", { is_group: 1, parent_item: this.state.group || undefined }));
		$r.find(".ic-new").on("click", () => frappe.new_doc("Item", { parent_item: this.state.group || undefined }));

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
		this.$grid.on("click", "tbody tr", (e) => this.select(e.currentTarget.dataset.n));
		this.$grid.on("dblclick", "tbody tr", (e) => frappe.set_route("Form", "Item", e.currentTarget.dataset.n));
		this.$grid.on("scroll", () => {
			const g = this.$grid[0];
			if (this.shown < this.rows.length && g.scrollTop + g.clientHeight > g.scrollHeight - 300) this.render_more();
		});
		this.$grid.on("mouseenter", ".ic-th[data-src]", (e) => {
			const rect = e.currentTarget.getBoundingClientRect();
			this.$pop.html(`<img src="${e.currentTarget.dataset.src}">`).css({ left: rect.right + 10, top: Math.min(rect.top - 90, window.innerHeight - 240) }).show();
		});
		this.$grid.on("mouseleave", ".ic-th[data-src]", () => this.$pop.hide());
		this.$grid.on("keydown", (e) => this.on_key(e));
		$(document).on("keydown.item_catalog", (e) => {
			if (frappe.get_route_str() !== "item-catalog") return;
			if (e.key === "/" && !$(e.target).is("input, textarea, select")) {
				e.preventDefault();
				$r.find(".ic-search").trigger("focus").trigger("select");
			}
		});
		this.$pv.on("click", "[data-act]", (e) => this.action(e.currentTarget.dataset.act, e.currentTarget.dataset));
	}

	init(ctx) {
		this.ctx = ctx;
		this.rights = ctx.rights;
		const s = this.state;
		const $wh = this.$root.find(".ic-wh");
		$wh.html(
			`<option value="">${__("Усі склади")}</option>` +
				ctx.warehouses.map((w) => `<option value="${frappe.utils.escape_html(w.name)}">${frappe.utils.escape_html(w.title || w.name)}</option>`).join("")
		);
		if (!ctx.warehouses.some((w) => w.name === s.warehouse)) s.warehouse = "";
		$wh.val(s.warehouse);
		if (!ctx.prices.some((p) => p.value === s.price)) s.price = ctx.default_price;
		this.$root
			.find(".ic-price")
			.html(ctx.prices.map((p) => `<option value="${frappe.utils.escape_html(p.value)}">${frappe.utils.escape_html(__(p.label))}</option>`).join(""))
			.val(s.price);
		this.$root.find(".ic-date").val(ctx.today);
		s.date = ctx.today;
		if (!this.rights.ledger) this.$root.find('.ic-chip[data-f="ledger_diff"]').remove();
		if (!this.rights.create) this.$root.find(".ic-new, .ic-group").remove();

		this.groups = {};
		this.children = {};
		for (const g of ctx.tree.groups) {
			this.groups[g.name] = g;
			(this.children[g.parent || ""] = this.children[g.parent || ""] || []).push(g);
		}
		if (s.group && !this.groups[s.group]) s.group = null;
		// відкрити шлях до вибраної групи
		for (let p = s.group && this.groups[s.group].parent; p; p = this.groups[p] && this.groups[p].parent) s.open[p] = true;
		this.ready = true;
		if (frappe.route_options && frappe.route_options.group && this.groups[frappe.route_options.group]) {
			s.group = frappe.route_options.group;
			frappe.route_options = null;
		}
		this.render_tree();
		this.load();
	}

	set_param(key, value) {
		this.state[key] = value;
		this.save();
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

	// ---------------------------------------------------------------- tree

	render_tree() {
		const s = this.state;
		const esc = frappe.utils.escape_html;
		const out = [
			`<div class="t ${s.group ? "" : "on"}" data-g="" style="--l:0"><span class="ar"></span><span class="nm">${__("Уся номенклатура")}</span><span class="c">${this.n(this.ctx.tree.count)}</span></div>`,
		];
		const walk = (parent, level) => {
			for (const g of this.children[parent] || []) {
				const kids = this.children[g.name];
				const open = !!s.open[g.name];
				out.push(
					`<div class="t ${s.group === g.name ? "on" : ""}" data-g="${esc(g.name)}" style="--l:${level}" title="${esc(g.title)}">` +
						`<span class="ar">${kids ? (open ? "▾" : "▸") : ""}</span><span class="nm">${esc(g.title)}</span><span class="c">${g.count ? this.n(g.count) : ""}</span></div>`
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
			.html(
				path.length
					? path.map((t, i) => (i === path.length - 1 ? `<b>${esc(t)}</b>` : esc(t))).join(" › ")
					: `<b>${__("Уся номенклатура")}</b>`
			);
	}

	// ---------------------------------------------------------------- rows

	params() {
		const s = this.state;
		return { group: s.group, search: s.search, warehouse: s.warehouse, price: s.price, date: s.date, flags: s.flags, sort: s.sort, desc: s.desc ? 1 : 0 };
	}

	load() {
		const seq = (this.seq = (this.seq || 0) + 1);
		this.$root.find(".ic-chip").each((_i, el) => $(el).toggleClass("on", this.state.flags.includes(el.dataset.f)));
		this.$root.find(".ic-count").text(__("Завантаження…"));
		frappe.call({ method: IC + "get_rows", args: { params: this.params() } }).then((r) => {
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
		frappe.call(IC + "get_context").then((r) => {
			this.ctx.tree = r.message.tree;
			this.init(Object.assign(r.message, { today: this.state.date || r.message.today }));
		});
	}

	columns() {
		return IC_VIEWS[this.state.view].cols.filter((c) => !IC_COLS[c].right || this.rights[IC_COLS[c].right]);
	}

	render_grid() {
		const s = this.state;
		this.$root.find(".ic-views button").each((_i, el) => $(el).toggleClass("on", el.dataset.v === s.view));
		const t = this.totals || { count: 0 };
		this.$root.find(".ic-count").text(`${this.n(t.count)} ${__("позицій")}${s.group ? " · " + __("з підгрупами") : ""}`);
		this.$root.find('.ic-chip[data-f="ledger_diff"] .n').text(t.ledger_diff && !s.flags.includes("ledger_diff") ? t.ledger_diff : "");
		const cols = (this.cols = this.columns());
		const price_label = (this.ctx.prices.find((p) => p.value === s.price) || {}).label || __("Ціна");
		const bands = [];
		for (const c of cols) {
			const b = IC_COLS[c].band;
			if (bands.length && bands[bands.length - 1].b === b) bands[bands.length - 1].n++;
			else bands.push({ b, n: 1 });
		}
		const arrow = (k) => (s.sort === k ? (s.desc ? " ↓" : " ↑") : "");
		const th = (k, label, cls = "", title = "") =>
			`<th data-s="${k}" class="${cls} ${s.sort === k ? "sorted" : ""}" title="${title}">${label}${arrow(k)}</th>`;
		let starts = new Set();
		cols.forEach((c, i) => {
			if (i === 0 || IC_COLS[cols[i - 1]].band !== IC_COLS[c].band) starts.add(c);
		});
		this.starts = starts;
		const head =
			`<thead><tr><th class="band" colspan="4"></th>${bands
				.map((b) => `<th class="band bl" colspan="${b.n}">${__(b.b === "price" ? this.short(price_label) : IC_BANDS[b.b])}</th>`)
				.join("")}</tr>` +
			`<tr class="h2"><th style="padding-left:10px;cursor:default"></th>${th("title", __("Найменування") + ` <span class="z">· ${__("артикул")}</span>`)}${th("code", __("Код"))}<th style="cursor:default">${__("Од.")}</th>` +
			cols
				.map((c) => {
					const sortable = !["min_stock", "cover_days", "unit_cost"].includes(c);
					const cls = `r ${starts.has(c) ? "bl" : ""}`;
					return sortable
						? th(c, __(IC_COLS[c].label), cls, __(IC_COLS[c].title || ""))
						: `<th class="${cls}" style="cursor:default" title="${__(IC_COLS[c].title || "")}">${__(IC_COLS[c].label)}</th>`;
				})
				.join("") +
			`</tr></thead>`;
		const foot =
			`<tfoot><tr><td></td><td>${__("Разом")}: ${this.n(t.count)}</td><td></td><td></td>` +
			cols
				.map((c) => {
					const v = { free: t.free, reserve: t.reserve, total: t.total, expected: t.expected, acc_amount: t.acc_amount, sold: t.sold }[c];
					const txt = v == null ? "" : c === "acc_amount" ? this.m(v) : this.n(v);
					return `<td class="r num ${starts.has(c) ? "bl" : ""} ${c === "reserve" ? "rs" : c === "expected" ? "inc" : ""}">${txt}</td>`;
				})
				.join("") +
			`</tr></tfoot>`;
		const empty = this.rows.length
			? ""
			: `<tr><td colspan="${4 + cols.length}"><div class="ic-empty">${
					s.search || s.flags.length ? __("Нічого не знайдено за пошуком і відборами") : __("У групі немає позицій")
			  }</div></td></tr>`;
		this.$grid.html(`<table>${head}<tbody>${empty}</tbody>${foot}</table>`);
		this.$tbody = this.$grid.find("tbody");
		this.shown = 0;
		this.render_more();
		this.$grid[0].scrollTop = 0;
	}

	render_more() {
		const part = this.rows.slice(this.shown, this.shown + IC_CHUNK);
		this.shown += part.length;
		this.$tbody.append(part.map((r) => this.row_html(r)).join(""));
	}

	row_html(r) {
		const esc = frappe.utils.escape_html;
		const s = this.state;
		const thumb = r.image
			? `<img class="ic-th" loading="lazy" src="${esc(r.image)}" data-src="${esc(r.image)}">`
			: `<span class="ic-th">${esc(this.initials(r.title))}</span>`;
		const cells = this.cols
			.map((c) => {
				const v = r[c];
				let cls = "num";
				let txt;
				if (c === "free") {
					txt = this.n(v);
					cls += v < -0.0005 ? " neg" : r.below_min ? " low" : Math.abs(v) < 0.0005 ? " z" : " free";
				} else if (c === "reserve") {
					txt = v ? this.n(v) : "—";
					cls += v ? " rs" : " z";
				} else if (c === "expected") {
					txt = v ? "+" + this.n(v) : "—";
					cls += v ? " inc" : " z";
				} else if (c === "total" || c === "sold") {
					txt = this.n(v);
					if (!v) cls += " z";
				} else if (c === "min_stock") {
					txt = v ? this.n(v) : "—";
					if (!v) cls += " z";
				} else if (c === "cover_days") {
					txt = v == null ? "—" : v > 999 ? "999+" : this.n(v);
					cls += v == null ? " z" : v < 7 ? " low" : "";
				} else if (c === "price") {
					txt = v == null ? "—" : this.m(v);
					if (v == null) cls += " z";
				} else if (c === "markup") {
					txt = v == null ? "—" : v + "%";
					cls = "mk" + (v != null && v < 15 ? " lo" : "");
				} else if (c === "acc_qty") {
					txt = v == null ? "—" : this.n(v);
					if (!v) cls += " z";
					if (r.ledger_diff) txt += `<span class="diff" title="${__("Не збігається з оперативним залишком")}: ${this.n(r.total)}"></span>`;
				} else if (c === "acc_amount") {
					txt = v ? this.m(v) : "—";
					if (!v) cls += " z";
				} else if (c === "unit_cost") {
					const u = r.acc_qty > 0.0005 && r.acc_amount > 0 ? r.acc_amount / r.acc_qty : null;
					txt = u == null ? "—" : this.m(u);
					if (u == null) cls += " z";
				}
				return `<td class="r ${cls} ${this.starts.has(c) ? "bl" : ""}">${txt}</td>`;
			})
			.join("");
		return (
			`<tr data-n="${esc(r.name)}" class="${r.name === this.sel ? "sel" : ""} ${r.disabled ? "dis" : ""}">` +
			`<td class="img">${thumb}</td>` +
			`<td class="name" title="${esc(r.title)}"><span class="nmv">${esc(r.title)}</span>${r.sku ? `<span class="art">${esc(r.sku)}</span>` : ""}</td>` +
			`<td class="code num">${esc(r.code || "")}</td><td class="u">${esc(this.short_uom(r.uom))}</td>${cells}</tr>`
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
		} else if (e.key === "Enter" && this.sel) {
			frappe.set_route("Form", "Item", this.sel);
		} else if (e.key === " ") {
			e.preventDefault();
			this.toggle_preview();
		} else if (e.key === "Escape" && this.state.preview) {
			this.toggle_preview();
		}
	}

	// ---------------------------------------------------------------- preview

	toggle_preview() {
		this.state.preview = !this.state.preview;
		this.save();
		this.render_preview();
	}

	render_preview() {
		this.$pv.toggleClass("off", !this.state.preview);
		if (!this.state.preview || !this.sel) {
			if (!this.sel) this.$pv.html(`<div class="ic-empty">${__("Виберіть позицію")}</div>`);
			return;
		}
		const name = this.sel;
		clearTimeout(this.pv_timer);
		this.pv_timer = setTimeout(() => {
			frappe.call({ method: IC + "get_card", args: { item: name, params: this.params() } }).then((r) => {
				if (this.sel === name) this.card_html(r.message);
			});
		}, 120);
	}

	card_html(c) {
		const esc = frappe.utils.escape_html;
		this.card = c;
		this.img_i = 0;
		const meta = [c.code, c.sku && `${__("арт.")} ${c.sku}`, ...(c.barcodes || []).map((b) => `${__("ШК")} ${b}`), c.uom].filter(Boolean).map(esc).join(" · ");
		const st = c.stock;
		const hero = `<div class="ic-hero">${
			c.images.length ? `<img class="main" src="${esc(c.images[0])}">` : `<span class="ph">${esc(this.initials(c.title))}</span>`
		}${
			c.images.length > 1 ? `<div class="ic-dots">${c.images.map((u, i) => `<img data-act="img" data-i="${i}" class="${i ? "" : "on"}" src="${esc(u)}">`).join("")}</div>` : ""
		}<button class="ic-btn sm up" data-act="upload" title="${__("Додати фото")}">＋ ${__("Фото")}</button>
		<button class="ic-btn sm x" data-act="close" title="${__("Закрити панель (Esc)")}">✕</button></div>`;

		const wh_rows = c.warehouses.length
			? c.warehouses
					.map(
						(w) =>
							`<span>${esc(w.title)}</span><span class="r num ${w.free < 0 ? "neg" : "free"}">${this.n(w.free)}</span><span class="r num ${w.reserve ? "rs" : "z"}">${
								w.reserve ? this.n(w.reserve) : "—"
							}</span><span class="r num">${this.n(w.total)}</span>`
					)
					.join("")
			: `<span class="z">${__("Немає залишку")}</span><span></span><span></span><span></span>`;
		const scale = Math.max(st.total, 0) + Math.max(st.expected, 0) || 1;
		const pct = (v) => Math.max(0, (v / scale) * 100).toFixed(1) + "%";
		const bar = `<div class="ic-sbar"><i style="width:${pct(st.free)};background:var(--bo-state-success,#16a34a)"></i><i style="width:${pct(
			st.reserve
		)};background:var(--bo-state-warn,#d97706)"></i><i style="width:${pct(st.expected)};background:#c7d7fe"></i></div>`;
		const note = [
			`${__("вільно")} ${this.n(st.free)}`,
			st.reserve ? `${__("резерв")} ${this.n(st.reserve)}` : "",
			st.expected ? `${__("очікується")} ${this.n(st.expected)}` : "",
			c.min_stock ? `${__("мін.")} ${this.n(c.min_stock)}` : "",
		]
			.filter(Boolean)
			.join(" · ");

		const docs = (list, doctype) =>
			list
				.map(
					(x) =>
						`<a data-act="doc" data-dt="${doctype}" data-dn="${esc(x.order)}">${esc(x.order)}${x.counterparty ? " · " + esc(x.counterparty) : ""}${
							x.date ? " · " + frappe.datetime.str_to_user(x.date) : ""
						}</a><span class="r num ${doctype === "Customer Order" ? "rs" : "inc"}">${this.n(x.qty)}</span>`
				)
				.join("");
		const reserves = c.reserves.length
			? `<div class="ic-sec"><h4>${__("Резерви")}</h4><div class="ic-kv2">${docs(c.reserves, "Customer Order")}</div></div>`
			: "";
		const expected = c.expected.length
			? `<div class="ic-sec"><h4>${__("Очікується від постачальників")}</h4><div class="ic-kv2">${docs(c.expected, "Supplier Order")}</div></div>`
			: "";

		const prices = c.prices
			.map(
				(p) =>
					`<span>${esc(__(p.label))}${p.date ? ` <span class="z">${frappe.datetime.str_to_user(p.date)}</span>` : ""}</span><span class="r num">${this.m(p.value)}</span>`
			)
			.join("");
		const cost = c.cost != null ? `<span>${__("Собівартість од. (бухоблік)")}</span><span class="r num">${this.m(c.cost)}</span>` : "";
		const price_sec =
			prices || cost
				? `<div class="ic-sec"><h4>${__("Ціни")}${this.rights.create ? `<a data-act="price">${__("встановити")} ›</a>` : ""}</h4><div class="ic-kv2">${prices}${cost}</div></div>`
				: `<div class="ic-sec"><h4>${__("Ціни")}${this.rights.create ? `<a data-act="price">${__("встановити")} ›</a>` : ""}</h4><span class="z">${__("Цін немає")}</span></div>`;

		let ledger = "";
		if (c.rights.ledger) {
			const at = c.accounting_total || { qty: 0, amount: 0 };
			const diff = Math.abs(at.qty - st.total) > 0.0005;
			ledger = `<div class="ic-sec"><h4>${__("Бухоблік")}</h4><div class="ic-kv">
				<span class="h">${__("Рахунок")}</span><span class="h r">${__("К-сть")}</span><span class="h r">${__("Сума")}</span><span></span>
				${
					c.accounting
						.map((a) => `<span>${esc(a.account)}</span><span class="r num">${this.n(a.qty)}</span><span class="r num">${this.m(a.amount)}</span><span></span>`)
						.join("") || `<span class="z">${__("Немає залишку")}</span><span></span><span></span><span></span>`
				}</div>${
					diff
						? `<div class="ic-alert">${__("Бухоблік")} ${this.n(at.qty)} ≠ ${__("оперативний залишок")} ${this.n(st.total)} (${__("різниця")} ${this.n(at.qty - st.total)})</div>`
						: ""
				}</div>`;
		}
		const sales = `<div class="ic-sec"><h4>${__("Продажі за {0} днів", [c.sold.days])}</h4><div class="ic-kv2">
			<span>${__("Продано")}</span><span class="r num">${this.n(c.sold.qty)} · ${this.m(c.sold.amount)}</span>
			<span>${__("Вільного залишку вистачить на")}</span><span class="r num">${c.cover_days == null ? "—" : "≈ " + this.n(c.cover_days) + " " + __("дн.")}</span>
		</div></div>`;

		this.$pv.html(
			hero +
				`<div class="ic-hd"><div class="n">${esc(c.title)}</div>${c.full_name ? `<div class="m">${esc(c.full_name)}</div>` : ""}<div class="m">${meta}</div></div>` +
				`<div class="ic-sec"><h4>${__("Залишки по складах")}<a data-act="report">${__("звіт")} ›</a></h4><div class="ic-kv">
					<span class="h">${__("Склад")}</span><span class="h r">${__("Вільно")}</span><span class="h r">${__("Резерв")}</span><span class="h r">${__("Всього")}</span>
					${wh_rows}</div>${bar}<div class="ic-note">${note}</div></div>` +
				reserves +
				expected +
				price_sec +
				ledger +
				sales +
				`<div class="ic-acts">
					<button class="ic-btn sm" data-act="open">${__("Відкрити")}</button>
					<button class="ic-btn sm" data-act="sell">${__("Замовлення покупця")}</button>
					<button class="ic-btn sm" data-act="buy">${__("Замовити постачальнику")}</button>
				</div>`
		);
	}

	action(act, data) {
		const c = this.card;
		if (!c) return;
		if (act === "close") this.toggle_preview();
		else if (act === "open") frappe.set_route("Form", "Item", c.name);
		else if (act === "doc") frappe.set_route("Form", data.dt, data.dn);
		else if (act === "img") {
			this.$pv.find(".ic-hero img.main").attr("src", c.images[+data.i]);
			this.$pv.find(".ic-dots img").each((i, el) => $(el).toggleClass("on", i === +data.i));
		} else if (act === "upload") {
			new frappe.ui.FileUploader({
				doctype: "Item",
				docname: c.name,
				folder: "Home/Attachments",
				restrictions: { allowed_file_types: ["image/*"] },
				on_success: (file) => {
					const done = () => this.reload_row(c.name);
					if (!c.images.length) frappe.call(IC + "set_image", { item: c.name, file_url: file.file_url }).then(done);
					else done();
				},
			});
		} else if (act === "report") {
			frappe.route_options = { item: c.name };
			frappe.set_route("query-report", "Stock Balance Report");
		} else if (act === "sell") this.new_with_item("Customer Order", c.name);
		else if (act === "buy") this.new_with_item("Supplier Order", c.name);
		else if (act === "price") this.new_with_item("Price Setting", c.name);
	}

	reload_row(name) {
		this.load();
		if (this.sel === name) this.render_preview();
	}

	new_with_item(doctype, item) {
		// новий документ з рядком товару в першій табличній частині, де є поле «item»
		frappe.model.with_doctype(doctype, () => {
			const doc = frappe.model.get_new_doc(doctype);
			const table = frappe.get_meta(doctype).fields.find(
				(f) => f.fieldtype === "Table" && frappe.get_meta(f.options) && frappe.meta.has_field(f.options, "item")
			);
			const go = () => frappe.set_route("Form", doctype, doc.name);
			if (!table) return go();
			frappe.model.with_doctype(table.options, () => {
				const row = frappe.model.add_child(doc, table.options, table.fieldname);
				row.item = item;
				if (this.state.warehouse && frappe.meta.has_field(doctype, "warehouse")) doc.warehouse = this.state.warehouse;
				go();
			});
		});
	}

	// ---------------------------------------------------------------- formatting

	n(v) {
		return this.fmt0.format(Math.round((+v || 0) * 1000) / 1000 || 0);
	}
	m(v) {
		return this.fmt2.format(Math.round((+v || 0) * 100) / 100 || 0);
	}
	short(label) {
		return label.length > 22 ? label.slice(0, 21) + "…" : label;
	}
	short_uom(u) {
		const map = { штука: "шт", кілограм: "кг", метр: "м", літр: "л", упаковка: "уп", "квадратний метр": "м²", "кубічний метр": "м³", пара: "пар", комплект: "компл", рулон: "рул", мішок: "міш", тонна: "т" };
		return map[(u || "").toLowerCase()] || u || "";
	}
	initials(title) {
		const w = (title || "").replace(/[^\p{L}\p{N} ]/gu, " ").split(/\s+/).filter((x) => /^\p{L}/u.test(x));
		return ((w[0] || "")[0] || "").toUpperCase() + ((w[1] || "")[0] || "").toLowerCase();
	}
}
