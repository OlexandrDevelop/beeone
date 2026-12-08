// «Підбір товарів» (user 2026-11-24: very fast, very convenient and clear; the approved mock-up
// artifacts/beeone-pidbir-tovariv.html; docs/склад/підбір-запасів.md).
// One window over the document: the groups, one search line (a scanner too), the rows with the free management balance,
// the accounting balance, the reserve, the expected receipt, the purchase price, the price with its markup, the
// profitability; the details of a row; the basket; «Перенести в документ» adds all the rows in one server call.
// Speed: the rows of a group / search come in one call (the server counts every figure for all the rows at once) and
// are kept per (group, search, price type) — a group opened again shows at once; the filters work in the browser.

frappe.provide("beeone_app.picker");

beeone_app.picker.API = "beeone_app.inventory.picker_api";
beeone_app.picker.DOCTYPES = [
	"Customer Order", "Sales Shipment", "Customer Return", "Supplier Order", "Supplier Invoice for Payment",
	"Purchase Receipt", "Supplier Return", "Stock Transfer", "Stock Write-off", "Stock Surplus", "Stock Count",
	"Stock Reservation", "Retail Receipt", "Sales Invoice for Payment",
];
beeone_app.picker.ISSUE = ["Sales Shipment", "Stock Transfer", "Stock Write-off", "Supplier Return", "Stock Reservation", "Retail Receipt"];
beeone_app.picker.SKIP_FIELDS = ["name", "doctype", "docstatus", "owner", "creation", "modified", "modified_by", "idx", "__islocal", "__unsaved", "__onload"];

frappe.dom.set_style(`
.hfp-back{position:fixed;inset:0;z-index:1060;background:rgb(15 23 42/.38);display:flex;align-items:center;justify-content:center;padding:2vh 1.5vw}
.hfp{--s:var(--fg-color,#fff);--s2:var(--subtle-fg,#f6f8fb);--ln:var(--border-color,#e3e8ef);--ln2:var(--subtle-accent,#eef2f7);
 --t:var(--text-color,#0f172a);--t2:var(--text-muted,#5b6b82);--t3:var(--text-light,#94a3b8);--a:var(--bf-accent,#2563eb);
 --aw:color-mix(in srgb,var(--a) 12%,transparent);--ok:#15803d;--okw:color-mix(in srgb,#15803d 13%,transparent);
 --wr:#b45309;--wrw:color-mix(in srgb,#f59e0b 18%,transparent);--er:#dc2626;--erw:color-mix(in srgb,#dc2626 12%,transparent);
 width:100%;max-width:1560px;height:96vh;background:var(--s);color:var(--t);border-radius:16px;box-shadow:0 20px 60px rgb(15 23 42/.3);
 display:flex;flex-direction:column;overflow:hidden;font-size:13px}
.hfp *{box-sizing:border-box}
.hfp-head{display:flex;align-items:center;gap:12px;padding:10px 16px;border-bottom:1px solid var(--ln);flex-wrap:wrap}
.hfp-head h1{font-size:16px;margin:0;font-weight:650}
.hfp-doc{color:var(--t2)}
.hfp-chips{display:flex;gap:8px;margin-left:auto;align-items:center;flex-wrap:wrap}
.hfp-chip{display:inline-flex;gap:6px;padding:4px 10px;border-radius:999px;background:var(--s2);border:1px solid var(--ln);font-size:12px;color:var(--t2)}
.hfp-chip b{color:var(--t);font-weight:600}
.hfp-seg{display:inline-flex;background:var(--s2);border:1px solid var(--ln);border-radius:9px;padding:2px}
.hfp-seg button{border:0;background:none;padding:4px 11px;border-radius:7px;font:inherit;font-size:12px;color:var(--t2);cursor:pointer}
.hfp-seg button.on{background:var(--s);color:var(--a);font-weight:600;box-shadow:0 1px 2px rgb(15 23 42/.15)}
.hfp-x{border:0;background:none;font-size:22px;line-height:1;color:var(--t3);cursor:pointer;padding:0 4px}
.hfp-bar{display:flex;gap:10px;align-items:center;padding:9px 16px;border-bottom:1px solid var(--ln);background:var(--s2);flex-wrap:wrap}
.hfp-search{flex:1;min-width:240px;display:flex;align-items:center;gap:8px;background:var(--s);border:1.5px solid var(--a);border-radius:10px;padding:0 12px;height:38px;box-shadow:0 0 0 4px var(--aw)}
.hfp-search input{border:0;outline:0;font:inherit;font-size:14px;flex:1;background:none;color:var(--t);min-width:0}
.hfp-kbd{font-size:11px;color:var(--t3);border:1px solid var(--ln);border-radius:5px;padding:0 6px}
.hfp-f{border:1px solid var(--ln);background:var(--s);border-radius:999px;padding:5px 11px;font:inherit;font-size:12px;color:var(--t2);cursor:pointer}
.hfp-f.on{border-color:var(--a);background:var(--aw);color:var(--a);font-weight:600}
.hfp-body{flex:1;display:grid;grid-template-columns:210px minmax(0,1fr) 280px;grid-template-rows:minmax(0,1fr);min-height:0}
.hfp-tree{border-right:1px solid var(--ln);overflow:auto;padding:8px 6px}
.hfp-node{display:flex;align-items:center;gap:6px;padding:5px 8px;border-radius:8px;cursor:pointer;color:var(--t2);white-space:nowrap}
.hfp-node:hover{background:var(--s2)}
.hfp-node.on{background:var(--aw);color:var(--a);font-weight:600}
.hfp-node .nm{overflow:hidden;text-overflow:ellipsis}
.hfp-node .cnt{margin-left:auto;font-size:11px;color:var(--t3)}
.hfp-fold{width:14px;flex:none;text-align:center;color:var(--t3)}
.hfp-mid{display:flex;flex-direction:column;min-width:0;min-height:0;overflow:hidden}
.hfp-crumbs{padding:7px 14px;color:var(--t2);font-size:12px;border-bottom:1px solid var(--ln2);display:flex;gap:8px;align-items:center;min-height:33px}
.hfp-crumbs b{color:var(--t)}
.hfp-rule{margin-left:auto;font-size:11.5px;background:var(--s2);border:1px solid var(--ln);border-radius:8px;padding:2px 8px}
.hfp-wrap{flex:1;overflow-y:auto;overflow-x:hidden;position:relative}
.hfp table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
.hfp th{position:sticky;top:0;background:var(--s);z-index:2;text-align:right;font-weight:550;color:var(--t2);font-size:11.5px;padding:7px 6px;border-bottom:1px solid var(--ln);white-space:nowrap}
.hfp th .sub{display:block;font-weight:400;color:var(--t3);font-size:10.5px}
.hfp td{padding:5px 6px;border-bottom:1px solid var(--ln2);text-align:right;white-space:nowrap}
.hfp .l{text-align:left}
.hfp tr.hfr{cursor:pointer}
.hfp tr.hfr:hover td{background:var(--s2)}
.hfp tr.hfr.sel td{background:var(--aw)}
.hfp tr.hfr.focus td:first-child{box-shadow:inset 3px 0 0 var(--a)}
.hfp tr.hfr.focus td{background:var(--aw)}
.hfp th,.hfp td{width:1%}
.hfp th.l,.hfp td.name{white-space:normal;width:60%;min-width:160px}
.hfp td.name .n{font-weight:550}
.hfp td.name .m{color:var(--t3);font-size:11px;margin-top:1px}
.hfp .z{color:var(--t3)}
.hfp .ok{color:var(--ok);font-weight:600}
.hfp-b{display:inline-block;font-size:10.5px;border-radius:6px;padding:0 6px;margin-left:4px}
.hfp-b.ok{background:var(--okw);color:var(--ok);font-weight:500}.hfp-b.wr{background:var(--wrw);color:var(--wr)}
.hfp-b.er{background:var(--erw);color:var(--er)}.hfp-b.mk{background:var(--aw);color:var(--a)}
.hfp .price{font-weight:650}
.hfp-step{display:inline-flex;align-items:center;border:1px solid var(--ln);border-radius:9px;overflow:hidden;background:var(--s)}
.hfp-step button{border:0;background:var(--s2);width:26px;height:27px;font-size:15px;color:var(--t2);cursor:pointer}
.hfp-step button:hover{background:var(--aw);color:var(--a)}
.hfp-step input{width:46px;height:27px;border:0;text-align:center;font:inherit;font-weight:600;outline:0;background:none;color:var(--t)}
.hfp-step.has{border-color:var(--a)}
.hfp.no-rs .c-rs,.hfp.no-ex .c-ex{display:none}
.hfp-step.short{border-color:var(--wr);box-shadow:0 0 0 2px var(--wrw)}
.hfp tr.det td{background:var(--s2);padding:0}
.hfp-det{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;padding:10px 14px 12px;text-align:left;white-space:normal}
.hfp-card{border:1px solid var(--ln);border-radius:10px;background:var(--s);padding:8px 12px}
.hfp-card h5{margin:0 0 5px;font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--t3)}
.hfp-kv{display:flex;justify-content:space-between;gap:10px;padding:3px 0;border-bottom:1px dashed var(--ln2)}
.hfp-kv:last-child{border:0}
.hfp-kv span{color:var(--t2)}
.hfp-cart{border-left:1px solid var(--ln);display:flex;flex-direction:column;min-height:0;background:var(--s2)}
.hfp-cart h3{margin:0;padding:11px 14px;font-size:14px;display:flex;align-items:center;gap:8px}
.hfp-cart h3 .c{background:var(--a);color:#fff;border-radius:999px;font-size:11px;padding:0 8px}
.hfp-cart h3 .clr{margin-left:auto;border:0;background:none;color:var(--t3);font:inherit;font-size:12px;cursor:pointer}
.hfp-items{flex:1;overflow:auto;padding:0 10px}
.hfp-ci{background:var(--s);border:1px solid var(--ln);border-radius:10px;padding:8px 10px;margin-bottom:7px}
.hfp-ci .t{font-weight:550;font-size:12.5px;display:flex;gap:6px}
.hfp-ci .t span{flex:1}
.hfp-ci .t button{border:0;background:none;color:var(--t3);cursor:pointer;padding:0}
.hfp-ci .r{display:flex;justify-content:space-between;margin-top:5px;color:var(--t2);font-variant-numeric:tabular-nums}
.hfp-ci .r b{color:var(--t)}
.hfp-ci .w{margin-top:5px;font-size:11.5px}
.hfp-empty{color:var(--t3);text-align:center;padding:36px 16px}
.hfp-total{padding:10px 14px;border-top:1px solid var(--ln);background:var(--s)}
.hfp-total .sum{font-size:18px;font-weight:700}
.hfp-go{width:100%;margin-top:8px;min-height:42px;padding:6px 10px;border:0;border-radius:10px;background:var(--a);color:#fff;font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.hfp-go:disabled{opacity:.5;cursor:default}
.hfp-keys{background:var(--s);display:flex;gap:12px;flex-wrap:wrap;padding:6px 16px;border-top:1px solid var(--ln);color:var(--t3);font-size:11.5px}
.hfp-keys kbd{font:inherit;border:1px solid var(--ln);border-bottom-width:2px;border-radius:5px;padding:0 5px;color:var(--t2);background:var(--s)}
.hfp-load{position:absolute;inset:0 0 auto 0;height:2px;background:linear-gradient(90deg,transparent,var(--a),transparent);animation:hfp-l 1s linear infinite;display:none;z-index:3}
.hfp.busy .hfp-load{display:block}
@keyframes hfp-l{from{transform:translateX(-100%)}to{transform:translateX(100%)}}
@media (max-width:1100px){.hfp-body{grid-template-columns:190px minmax(0,1fr) 250px}.hfp .c-ex,.hfp .c-rs{display:none}}
@media (max-width:820px){.hfp-back{padding:0}.hfp{height:100%;border-radius:0}.hfp-body{grid-template-columns:1fr;grid-template-rows:auto minmax(0,1fr) auto}
 .hfp-tree{max-height:110px;border-right:0;border-bottom:1px solid var(--ln);display:flex;flex-wrap:wrap;gap:4px}
 .hfp-tree .hfp-node{padding-left:8px!important}.hfp-tree .hfp-fold{display:none}
 .hfp-cart{border-left:0;border-top:1px solid var(--ln);max-height:34vh}.hfp-items{display:none}
 .hfp .c-ld,.hfp .c-buy,.hfp .c-pr{display:none}.hfp th.l,.hfp td.name{min-width:0}.hfp th .sub{display:none}
 .hfp-step button{width:22px}.hfp-step input{width:34px}.hfp td,.hfp th{padding:5px 4px}.hfp-keys{display:none}.hfp-det{grid-template-columns:1fr}}
`, "hf-picker");

beeone_app.picker.fmt = (v) => (v == null ? "—" : Number(v).toLocaleString("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
beeone_app.picker.qn = (v) => (v ? Number(v).toLocaleString("uk-UA", { maximumFractionDigits: 3 }) : '<span class="z">—</span>');
beeone_app.picker.pc = (v) => `${String(Math.round(v * 100) / 100).replace(".", ",")} %`;

// a draft, or a posted document edited in place (core posted_edit: Customer Order and the other POSTED_EDITABLE), T-2778
beeone_app.picker.editable = (frm) =>
	frm.doc.docstatus === 0 || (frm.doc.docstatus === 1 && !!(frappe.model.beeone_posted_editable && frappe.model.beeone_posted_editable(frm.doc)));

beeone_app.picker.open = function (frm) {
	if (!beeone_app.picker.editable(frm)) return;
	if (beeone_app.picker.current) beeone_app.picker.current.close();
	return frappe
		.call({ method: `${beeone_app.picker.API}.context`, args: { caller_doctype: frm.doctype, doc: frm.doc } })
		.then((r) => { beeone_app.picker.current = new beeone_app.picker.Picker(frm, r.message); });
};

beeone_app.picker.Picker = class {
	constructor(frm, ctx) {
		this.frm = frm;
		this.ctx = ctx;
		this.params = ctx.params;
		this.price_type = this.params.price_type || null;
		this.doc_price_type = this.price_type;
		this.group = this.params.item_group || null;
		this.search = "";
		this.filter = beeone_app.picker.ISSUE.includes(frm.doctype) ? "stock" : "all";
		this.rows = [];
		this.focus = 0;
		this.open_item = null;
		this.details = {};
		this.cache = {};
		this.cart = new Map();
		this.seq = 0;
		this.children = {};
		this.byName = {};
		(ctx.groups || []).forEach((g) => {
			this.byName[g.name] = g;
			(this.children[g.parent || ""] = this.children[g.parent || ""] || []).push(g);
		});
		this.expanded = new Set(this.path(this.group).map((g) => g.name));
		this.render();
		this.load();
	}

	path(name) {
		const out = [];
		let g = name && this.byName[name];
		while (g && out.length < 30) { out.unshift(g); g = g.parent && this.byName[g.parent]; }
		return out;
	}

	render() {
		const p = this.params;
		const title = [__(this.frm.doctype), this.frm.doc.counterparty_name || this.frm.doc.counterparty || ""].filter(Boolean).join(" · ");
		const types = (this.ctx.price_types || [])
			.map((t) => `<button data-t="${t.name}" class="${t.name === this.price_type ? "on" : ""}">${frappe.utils.escape_html(t.title)}</button>`).join("");
		this.$back = $(`<div class="hfp-back"><div class="hfp" role="dialog" aria-label="${__("Підбір товарів")}">
			<div class="hfp-head"><h1>${__("Підбір товарів")}</h1><span class="hfp-doc">→ ${frappe.utils.escape_html(title)}</span>
				<div class="hfp-chips">
					${p.warehouse ? `<span class="hfp-chip">${__("Склад")} <b class="wh"></b></span>` : ""}
					${types ? `<span class="hfp-chip">${__("Тип цін")}</span><div class="hfp-seg">${types}</div>` : ""}
					<button class="hfp-x" title="${__("Закрити")} (Esc)">×</button>
				</div></div>
			<div class="hfp-bar">
				<div class="hfp-search"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="color:var(--a)"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
					<input class="q" placeholder="${__("Назва, код, артикул або штрихкод — чи просто скануйте товар")}" autocomplete="off"><span class="hfp-kbd">/</span></div>
				<div class="hfp-filters">
					<button class="hfp-f" data-f="stock">${__("Є на складі")}</button>
					<button class="hfp-f" data-f="ledger">${__("Є в бухобліку")}</button>
					${p.counterparty ? `<button class="hfp-f" data-f="buyer">${__("Купував цей клієнт")}</button>` : ""}
					<button class="hfp-f" data-f="all">${__("Усі")}</button>
				</div></div>
			<div class="hfp-body">
				<div class="hfp-tree"></div>
				<div class="hfp-mid"><div class="hfp-crumbs"></div><div class="hfp-wrap"><div class="hfp-load"></div><table>
					<thead><tr><th class="l">${__("Номенклатура")}</th>
					<th>${__("Вільний")}<span class="sub">${__("управл., склад")}</span></th>
					<th class="c-ld">${__("Організація")}<span class="sub">${__("бухоблік")}</span></th>
					<th class="c-rs">${__("Резерв")}</th><th class="c-ex">${__("Очікується")}</th>
					${this.ctx.show_purchase ? `<th class="c-buy">${__("Закупка")}</th>` : ""}
					<th class="pth"></th>${this.ctx.show_purchase ? `<th class="c-pr">${__("Рентаб.")}</th>` : ""}<th>${__("Кількість")}</th></tr></thead>
					<tbody></tbody></table></div></div>
				<div class="hfp-cart"><h3>${__("У документ")} <span class="c">0</span><button class="clr">${__("Очистити")}</button></h3>
					<div class="hfp-items"></div>
					<div class="hfp-total"><div class="hfp-kv"><span>${__("Позицій")}</span><b class="tpos">0</b></div>
						<div class="hfp-kv"><span>${__("Сума")}</span><b class="sum tsum">0,00</b></div>
						<button class="hfp-go" disabled>${__("Перенести в документ")}</button></div></div>
			</div>
			<div class="hfp-keys"><span><kbd>/</kbd> ${__("пошук")}</span><span><kbd>↑</kbd><kbd>↓</kbd> ${__("рядок")}</span>
				<span><kbd>Enter</kbd> +1</span><span><kbd>+</kbd><kbd>−</kbd> ${__("кількість")}</span><span><kbd>Space</kbd> ${__("деталі")}</span>
				<span><kbd>Ctrl</kbd>+<kbd>Enter</kbd> ${__("перенести в документ")}</span><span><kbd>Esc</kbd> ${__("закрити")}</span>
				<span>${__("сканер штрихкодів — у будь-який момент")}</span></div>
		</div></div>`).appendTo(document.body);
		this.$ = this.$back.find(".hfp");
		this.$tbody = this.$.find("tbody");
		this.$q = this.$.find(".q");
		if (p.warehouse) frappe.db.get_value("Business Unit", p.warehouse, "title").then((r) => this.$.find(".wh").text((r.message && r.message.title) || p.warehouse));
		this.$.find(`.hfp-f[data-f="${this.filter}"]`).addClass("on");
		this.bind();
		this.draw_tree();
		this.draw_cart();
		setTimeout(() => this.$q.trigger("focus"), 30);
	}

	bind() {
		const me = this;
		this.$back.on("mousedown", (e) => { if (e.target === this.$back[0]) this.leave(); });
		this.$.on("click", ".hfp-x", () => this.leave());
		this.$.on("click", ".hfp-node", function (e) {
			const name = $(this).attr("data-g") || null;
			if ($(e.target).closest(".hfp-fold").length && me.children[name]) {
				me.expanded.has(name) ? me.expanded.delete(name) : me.expanded.add(name);
				me.draw_tree();
				return;
			}
			me.group = name;
			if (name) me.expanded.add(name);
			me.search = "";
			me.$q.val("");
			me.draw_tree();
			me.load(true);
		});
		this.$.on("click", ".hfp-seg button", function () {
			me.price_type = $(this).attr("data-t");
			me.$.find(".hfp-seg button").removeClass("on");
			$(this).addClass("on");
			me.details = {};
			me.load();
		});
		this.$.on("click", ".hfp-f", function () {
			me.filter = $(this).attr("data-f");
			me.$.find(".hfp-f").removeClass("on");
			$(this).addClass("on");
			me.focus = 0;
			me.draw_rows();
		});
		this.$.on("click", ".hfp-step button", function (e) {
			e.stopPropagation();
			me.add($(this).attr("data-i"), +$(this).attr("data-d"));
		});
		this.$.on("click", ".hfp-step input", (e) => e.stopPropagation());
		this.$.on("change", ".hfp-step input", function () {
			me.set_qty($(this).attr("data-i"), flt(String(this.value).replace(",", ".")));
		});
		this.$.on("keydown", ".hfp-step input", function (e) {
			if (e.key === "Enter" && !e.ctrlKey) {
				e.preventDefault();
				me.set_qty($(this).attr("data-i"), flt(String(this.value).replace(",", ".")));
				me.$q.trigger("focus");
			}
		});
		this.$.on("click", "tr.hfr", function () {
			const item = $(this).attr("data-i");
			me.focus = me.visible().findIndex((r) => r.item === item);
			me.toggle(item);
		});
		this.$.on("click", ".hfp-ci button", function () { me.set_qty($(this).attr("data-i"), 0); });
		this.$.on("click", ".clr", () => { this.cart.clear(); this.draw_rows(); this.draw_cart(); });
		this.$.on("click", ".hfp-go", () => this.transfer());
		this.$q.on("input", () => {
			clearTimeout(this.timer);
			this.timer = setTimeout(() => { this.search = this.$q.val().trim(); this.load(true); }, 180);
		});
		this.$q.on("keydown", (e) => {
			if (e.key === "Enter" && !e.ctrlKey) {
				e.preventDefault();
				e.stopPropagation();
				clearTimeout(this.timer);
				const text = this.$q.val().trim();
				// a scanner (or Enter in the search): one found row gets +1 at once, the line is selected for the next scan
				const go = () => {
					const rows = this.visible();
					if (rows.length === 1 || (rows.length && /^\d{6,}$/.test(text))) {
						this.add(rows[0].item, 1);
						this.$q.trigger("select");
					} else if (rows.length) {
						this.$q.trigger("blur");
					}
				};
				if (text !== this.search) { this.search = text; this.load(true).then(go); } else go();
			}
		});
		this.key = (e) => this.keydown(e);
		window.addEventListener("keydown", this.key, true);
	}

	keydown(e) {
		if (!this.$back || !document.body.contains(this.$back[0])) return;
		const in_q = e.target === this.$q[0];
		const in_input = in_q || $(e.target).is("input, textarea, select");
		// the keys of the picker do not reach the form below (Ctrl+Enter there is «Провести і закрити», Esc closes it)
		if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); this.leave(); return; }
		if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopPropagation(); this.transfer(); return; }
		if (e.key === "/" && !in_input) { e.preventDefault(); this.$q.trigger("focus").trigger("select"); return; }
		const rows = this.visible();
		if (!rows.length) return;
		if (e.key === "ArrowDown" || e.key === "ArrowUp") {
			e.preventDefault();
			e.stopPropagation();
			if (in_q) this.$q.trigger("blur");
			this.focus = Math.max(0, Math.min(rows.length - 1, this.focus + (e.key === "ArrowDown" ? 1 : -1)));
			this.draw_rows(true);
			return;
		}
		if (in_input) return;
		const row = rows[this.focus];
		if (!row) return;
		if (e.key === "Enter" || e.key === "+" || e.key === "=") { e.preventDefault(); e.stopPropagation(); this.add(row.item, 1); }
		else if (e.key === "-") { e.preventDefault(); e.stopPropagation(); this.add(row.item, -1); }
		else if (e.key === " ") { e.preventDefault(); e.stopPropagation(); this.toggle(row.item); }
		else if (/^\d$/.test(e.key)) {
			// a digit on a row: type the quantity right away
			e.preventDefault();
			const $in = this.$tbody.find(`tr.hfr[data-i="${row.item}"] .hfp-step input`);
			$in.val(e.key).trigger("focus");
			$in[0].setSelectionRange(1, 1);
		} else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
			// any letter goes to the search
			this.$q.trigger("focus");
		}
	}

	// a filled basket is not lost by a stray Esc or click: the second one within 3 s closes
	leave() {
		if (this.cart.size && !(this.armed && Date.now() - this.armed < 3000)) {
			this.armed = Date.now();
			frappe.show_alert({ message: __("У кошику {0} поз. — ще раз Esc, щоб закрити без перенесення", [this.cart.size]), indicator: "orange" }, 3);
			return;
		}
		this.close();
	}

	close() {
		window.removeEventListener("keydown", this.key, true);
		this.$back && this.$back.remove();
		this.$back = null;
		if (beeone_app.picker.current === this) beeone_app.picker.current = null;
	}

	key_of() {
		return [this.group || "", this.search, this.price_type || ""].join("\u0001");
	}

	load(reset_focus) {
		const key = this.key_of();
		if (reset_focus) { this.focus = 0; this.open_item = null; }
		this.draw_crumbs();
		if (this.cache[key]) {
			this.take(this.cache[key]);
			return Promise.resolve();
		}
		const seq = ++this.seq;
		this.$.addClass("busy");
		const params = Object.assign({}, this.params, {
			item_group: this.search ? null : this.group, search: this.search, price_type: this.price_type,
			remember: this.search ? 0 : 1,
		});
		return frappe.xcall(`${beeone_app.picker.API}.rows`, { params }).then((r) => {
			this.cache[key] = r;
			if (seq !== this.seq) return;
			this.$.removeClass("busy");
			this.take(r);
		}).catch(() => this.$.removeClass("busy"));
	}

	take(r) {
		this.rows = r.rows || [];
		this.limited = r.limited;
		this.rows.forEach((x) => {
			const c = this.cart.get(x.item);
			if (c) c.row = x;
		});
		this.draw_crumbs();
		this.draw_rows();
		this.draw_cart();
	}

	visible() {
		const f = this.filter;
		if (f === "stock") return this.rows.filter((r) => r.free > 0 || this.cart.has(r.item));
		if (f === "ledger") return this.rows.filter((r) => r.ledger > 0 || this.cart.has(r.item));
		if (f === "buyer") return this.rows.filter((r) => r.bought || this.cart.has(r.item));
		return this.rows;
	}

	markup_of(group) {
		const table = (this.ctx.markups || {})[this.price_type] || {};
		for (const g of this.path(group).reverse()) if (table[g.name] != null) return table[g.name];
		return null;
	}

	draw_tree() {
		const esc = frappe.utils.escape_html;
		const table = (this.ctx.markups || {})[this.price_type] || {};
		const node = (g, depth) => {
			const kids = this.children[g.name] || [];
			const open = this.expanded.has(g.name);
			const mk = table[g.name];
			let html = `<div class="hfp-node ${g.name === this.group ? "on" : ""}" data-g="${g.name}" style="padding-left:${8 + depth * 14}px" title="${esc(g.title)}">
				<span class="hfp-fold">${kids.length ? (open ? "▾" : "▸") : "·"}</span><span class="nm">${esc(g.title)}</span>
				${mk != null ? `<span class="hfp-b ok">+${beeone_app.picker.pc(mk)}</span>` : ""}${g.items ? `<span class="cnt">${g.items}</span>` : ""}</div>`;
			if (open) kids.forEach((k) => { html += node(k, depth + 1); });
			return html;
		};
		this.$.find(".hfp-tree").html(
			`<div class="hfp-node ${!this.group ? "on" : ""}" data-g=""><span class="hfp-fold">◆</span><span class="nm">${__("Усі товари")}</span></div>` +
			(this.children[""] || []).map((g) => node(g, 0)).join("")
		);
		this.draw_rule();
	}

	draw_crumbs() {
		const esc = frappe.utils.escape_html;
		let html;
		if (this.search) {
			html = `${__("Пошук")}: <b>«${esc(this.search)}»</b> — ${__("в усіх групах")}`;
		} else {
			const p = this.path(this.group);
			html = p.length ? p.map((g, i) => (i === p.length - 1 ? `<b>${esc(g.title)}</b>` : esc(g.title))).join(" › ") : `<b>${__("Усі товари")}</b>`;
		}
		const shown = this.visible().length;
		html += ` <span class="z">· ${shown}${this.limited ? "+" : ""} ${__("поз.")}</span>`;
		this.$.find(".hfp-crumbs").html(html + '<span class="hfp-rule" style="display:none"></span>');
		this.draw_rule();
	}

	draw_rule() {
		const mk = this.markup_of(this.group);
		const title = ((this.ctx.price_types || []).find((t) => t.name === this.price_type) || {}).title;
		const $r = this.$.find(".hfp-rule");
		if (mk != null && !this.search) $r.text(`${__("Націнка групи")} «${title}»: +${beeone_app.picker.pc(mk)} ${__("від останньої закупки")}`).show();
		else if (this.limited) $r.text(__("Показано перші 300 — уточніть пошук або виберіть групу")).show();
		else $r.hide();
	}

	toggle(item) {
		this.open_item = this.open_item === item ? null : item;
		this.draw_rows();
		if (this.open_item && !this.details[item]) {
			frappe.xcall(`${beeone_app.picker.API}.detail`, { item, params: this.params }).then((d) => {
				this.details[item] = d;
				if (this.open_item === item) this.draw_rows();
			});
		}
	}

	row_html(r, i) {
		const { fmt, qn, pc } = beeone_app.picker;
		const esc = frappe.utils.escape_html;
		const c = this.cart.get(r.item);
		const qty = c ? c.qty : 0;
		const prof = r.price && r.cost ? ((r.price - r.cost) / r.price) * 100 : null;
		const ledger = r.ledger !== r.free + r.reserve && r.ledger
			? `${qn(r.ledger)}<span class="hfp-b wr" title="${__("Бухгалтерський залишок відрізняється від управлінського")}">≠</span>` : qn(r.ledger);
		let price;
		if (r.price == null) price = this.price_type ? `<span class="hfp-b er">${__("немає ціни")}</span>` : '<span class="z">—</span>';
		else price = fmt(r.price) + (r.markup ? `<span class="hfp-b mk">+${pc(r.markup)}</span>` : "")
			+ (r.buy && r.price < r.buy ? `<span class="hfp-b er">${__("нижче закупки")}</span>` : "");
		const short = qty && beeone_app.picker.ISSUE.includes(this.frm.doctype) && qty > r.free;
		return `<tr class="hfr ${qty ? "sel" : ""} ${i === this.focus ? "focus" : ""}" data-i="${r.item}">
			<td class="l name"><div class="n">${esc(r.name || r.code)}</div><div class="m">${esc(r.code || "")}${r.sku ? ` · ${__("арт.")} ${esc(r.sku)}` : ""} · ${esc(r.uom || "")}${r.bought ? ` · <span class="hfp-b ok">${__("купував")}</span>` : ""}</div></td>
			<td class="${r.free > 0 ? "ok" : "z"}">${qn(r.free)}</td>
			<td class="c-ld">${ledger}</td><td class="c-rs">${qn(r.reserve)}</td><td class="c-ex">${qn(r.expected)}</td>
			${this.ctx.show_purchase ? `<td class="c-buy z">${fmt(r.buy)}</td>` : ""}
			<td class="price">${price}</td>
			${this.ctx.show_purchase ? `<td class="c-pr">${prof == null ? '<span class="z">—</span>' : `<span class="hfp-b ${prof < 0 ? "er" : prof < 5 ? "wr" : "ok"}">${pc(Math.round(prof * 10) / 10)}</span>`}</td>` : ""}
			<td><span class="hfp-step ${qty ? "has" : ""} ${short ? "short" : ""}"${short ? ` title="${__("Більше, ніж вільний залишок")}"` : ""}><button data-d="-1" data-i="${r.item}" tabindex="-1">−</button><input data-i="${r.item}" value="${qty || ""}" placeholder="0" inputmode="decimal"><button data-d="1" data-i="${r.item}" tabindex="-1">+</button></span></td></tr>`
			+ (this.open_item === r.item ? this.detail_html(r) : "");
	}

	detail_html(r) {
		const { fmt, qn, pc } = beeone_app.picker;
		const esc = frappe.utils.escape_html;
		const span = this.$.find("thead th:visible").length;
		const d = this.details[r.item];
		if (!d) return `<tr class="det"><td colspan="${span}"><div class="hfp-det z">${__("Завантаження…")}</div></td></tr>`;
		const kv = (a, b) => `<div class="hfp-kv"><span>${a}</span><b>${b}</b></div>`;
		const wh = d.warehouses.map((w) => kv(esc(w.title), qn(w.qty))).join("") || `<div class="z">${__("Немає залишків")}</div>`;
		const prices = d.prices.map((p) => kv(esc(p.title) + (p.markup ? ` (+${pc(p.markup)})` : ""), fmt(p.price))).join("");
		const buys = d.purchases.map((p) => kv(`${frappe.datetime.str_to_user(p.date)} · ${esc(p.supplier || "")}`, fmt(p.price))).join("");
		const sales = d.sales.map((s) => kv(`${frappe.datetime.str_to_user(s.date)} · ${qn(s.qty)} ${esc(r.uom || "")}`, fmt(s.price))).join("");
		return `<tr class="det"><td colspan="${span}"><div class="hfp-det">
			<div class="hfp-card"><h5>${__("Залишки по складах")}</h5>${wh}${kv(__("Бухоблік (організація)"), qn(r.ledger))}${this.ctx.show_purchase ? kv(__("Собівартість партій"), r.cost ? fmt(r.cost) : "—") : ""}</div>
			<div class="hfp-card"><h5>${__("Ціни")}${buys ? " · " + __("останні закупівлі") : ""}</h5>${prices}${buys}</div>
			<div class="hfp-card"><h5>${__("Продажі цьому клієнту")}</h5>${sales || `<div class="z">${this.params.counterparty ? __("Ще не купував") : __("Контрагента не вибрано")}</div>`}</div>
		</div></td></tr>`;
	}

	draw_rows(scroll) {
		const rows = this.visible();
		if (this.focus >= rows.length) this.focus = Math.max(0, rows.length - 1);
		const title = ((this.ctx.price_types || []).find((t) => t.name === this.price_type) || {}).title;
		this.$.find(".pth").text(title ? `${__("Ціна")} ${title}` : __("Ціна"));
		// a column empty in the whole list gives its place to the names
		this.$.toggleClass("no-rs", !rows.some((r) => r.reserve)).toggleClass("no-ex", !rows.some((r) => r.expected));
		const span = this.$.find("thead th:visible").length;
		this.$tbody.html(rows.map((r, i) => this.row_html(r, i)).join("") ||
			`<tr><td colspan="${span}" class="l z" style="padding:30px">${this.rows.length ? __("За цим фільтром нічого немає — виберіть «Усі».") : __("Нічого не знайдено.")}</td></tr>`);
		this.$.find(".hfp-crumbs .z").text(`· ${rows.length}${this.limited ? "+" : ""} ${__("поз.")}`);
		if (scroll) {
			const tr = this.$tbody.find("tr.hfr.focus")[0];
			if (tr) tr.scrollIntoView({ block: "nearest" });
		}
	}

	find(item) {
		return this.rows.find((r) => r.item === item) || (this.cart.get(item) || {}).row;
	}

	add(item, delta) {
		const c = this.cart.get(item);
		this.set_qty(item, Math.max(0, (c ? c.qty : 0) + delta));
	}

	set_qty(item, qty) {
		const row = this.find(item);
		if (!row) return;
		qty = Math.max(0, Math.round(flt(qty) * 1000) / 1000);
		if (qty) this.cart.set(item, { row, qty });
		else this.cart.delete(item);
		const i = this.visible().findIndex((r) => r.item === item);
		const $tr = this.$tbody.find(`tr.hfr[data-i="${item}"]`);
		if ($tr.length && i >= 0) $tr.replaceWith(this.row_html(row, i).replace(/<tr class="det"[\s\S]*$/, ""));
		else this.draw_rows();
		this.draw_cart();
	}

	draw_cart() {
		const { fmt, qn } = beeone_app.picker;
		const esc = frappe.utils.escape_html;
		const issue = beeone_app.picker.ISSUE.includes(this.frm.doctype);
		let sum = 0;
		const list = [...this.cart.entries()];
		this.$.find(".hfp-items").html(list.length ? list.map(([item, c]) => {
			const price = c.row.price || 0;
			sum += price * c.qty;
			const short = c.qty > c.row.free;
			return `<div class="hfp-ci"><div class="t"><span>${esc(c.row.name)}</span><button data-i="${item}" title="${__("Прибрати")}">✕</button></div>
				<div class="r"><span>${qn(c.qty)} ${esc(c.row.uom || "")} × ${fmt(c.row.price)}</span><b>${fmt(price * c.qty)}</b></div>
				${short && issue ? `<div class="w"><span class="hfp-b wr">${__("вільно лише")} ${Math.max(0, c.row.free).toLocaleString("uk-UA")}${c.row.expected ? ` · ${__("очікується")} ${qn(c.row.expected)}` : ""}</span></div>` : ""}</div>`;
		}).join("") : `<div class="hfp-empty">${__("Введіть кількість, натисніть «+» або Enter у рядку, чи проскануйте штрихкод.")}</div>`);
		this.$.find(".hfp-cart .c").text(list.length);
		this.$.find(".tpos").text(list.length);
		this.$.find(".tsum").text(fmt(sum));
		this.$.find(".hfp-go").prop("disabled", !list.length)
			.text(list.length ? `${__("Перенести в документ")} · ${list.length} ${__("поз.")} · ${fmt(sum)}` : __("Перенести в документ"));
	}

	transfer() {
		if (!this.cart.size || this.busy) return;
		// the price of the document's price type is set by the document itself; another type chosen here goes as a price
		const own = this.price_type && this.price_type !== this.doc_price_type;
		const selected = [...this.cart.entries()].map(([item, c]) => {
			const row = { item, qty: c.qty, uom: c.row.uom };
			if (own && c.row.price != null) row.price = c.row.price;
			return row;
		});
		this.busy = true;
		this.$.find(".hfp-go").prop("disabled", true).text(__("Переношу…"));
		frappe.xcall(`${beeone_app.picker.API}.transfer`, {
			caller_doctype: this.frm.doctype, doc: this.frm.doc, selected, params: this.params,
		}).then((r) => {
			beeone_app.picker.apply(this.frm, r.doc);
			const msgs = [...(r.errors || []), ...(r.warnings || [])];
			if (msgs.length) frappe.msgprint({ title: __("Підбір товарів"), message: msgs.map(frappe.utils.escape_html).join("<br>"), indicator: (r.errors || []).length ? "red" : "orange" });
			else frappe.show_alert({ message: __("Перенесено позицій: {0}", [selected.length]), indicator: "green" });
			this.close();
		}).catch(() => {
			this.busy = false;
			this.draw_cart();
		});
	}
};

// the document from the server into the form: the fields and the table parts (the new rows get local names)
beeone_app.picker.apply = function (frm, doc) {
	if (!doc) return;
	const meta = frappe.get_meta(frm.doctype);
	(meta.fields || []).forEach((df) => {
		const value = doc[df.fieldname];
		if (value === undefined || beeone_app.picker.SKIP_FIELDS.includes(df.fieldname)) return;
		if (frappe.model.table_fields.includes(df.fieldtype)) {
			frm.doc[df.fieldname] = (value || []).map((row, i) => {
				const out = Object.assign({}, row, {
					doctype: df.options, parent: frm.doc.name, parenttype: frm.doctype, parentfield: df.fieldname, idx: i + 1,
				});
				if (!out.name) Object.assign(out, { name: frappe.utils.get_random(10), __islocal: 1, __unsaved: 1 });
				out.docstatus = 0;
				frappe.model.add_to_locals(out);
				return out;
			});
		} else if (!frappe.model.no_value_type.includes(df.fieldtype)) {
			frm.doc[df.fieldname] = value;
		}
	});
	frm.dirty();
	frm.refresh_fields();
};

// «Підбір» in the toolbar of the table «Запаси» of every document with the picker; the old triggers open it too
beeone_app.picker.DOCTYPES.forEach((doctype) => {
	frappe.ui.form.on(doctype, {
		refresh(frm) {
			const grid = frm.fields_dict.inventory && frm.fields_dict.inventory.grid;
			if (!grid) return;
			if (!beeone_app.picker.editable(frm)) {
				grid.custom_buttons[__("Підбір")] && grid.custom_buttons[__("Підбір")].addClass("hidden");
				return;
			}
			if (!grid.custom_buttons[__("Підбір")]) grid.add_custom_button(__("Підбір"), () => beeone_app.picker.open(frm));
			else grid.custom_buttons[__("Підбір")].removeClass("hidden");
			// the beeone table bar shows the custom buttons of the grid
			if (window.beeone && beeone.form && beeone.form.render_tp) setTimeout(() => beeone.form.render_tp(frm), 0);
		},
		pick_items(frm) {
			beeone_app.picker.open(frm);
		},
	});
});
