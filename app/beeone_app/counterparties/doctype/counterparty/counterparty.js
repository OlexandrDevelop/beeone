// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма елемента контрагента (KNT-050): шапка — найменування, вид, ознаки.
// Вкладки (Основне, Договори, Контактні особи, Банківські рахунки, Додатково) — розмітка доктайпу.
// Кнопки: «Записати і закрити», «Досьє», «Створити на підставі», «Створити договір».
// Lists of the tabs «Договори», «Контактні особи», «Банківські рахунки»: records of the counterparty with links.
function render_related(frm, fieldname, doctype, fields, title_field, filters) {
	const wrapper = frm.fields_dict[fieldname] && frm.fields_dict[fieldname].$wrapper;
	if (!wrapper) return;
	if (frm.is_new()) return wrapper.html("");
	frappe.db.get_list(doctype, { filters, fields, order_by: "creation asc", limit: 100 }).then((rows) => {
		const items = rows.map((r) => {
			const title = frappe.utils.escape_html(r[title_field] || r.name);
			const main = frm.doc.main_contract === r.name && doctype === "Counterparty Contract" ? ` <b>(${__("Main")})</b>` : "";
			return `<li><a href="${frappe.utils.get_form_link(doctype, r.name)}">${title}</a>${main}</li>`;
		});
		wrapper.html(`<ul class="list-unstyled">${items.join("")}</ul>`);
	});
}

// The label of `edrpou` follows the kind (docs/контрагенти/контрагенти.md): «Код ЄДРПОУ» for a legal entity, «РНОКПП» for the rest.
function set_code_label(frm) {
	const label = frm.doc.counterparty_kind === "legal_entity" ? __("Код ЄДРПОУ") : __("РНОКПП");
	frm.set_df_property("edrpou", "label", label);
}

// The command bar of the platform form shows the commands of the catalog from beeone.form.COMMANDS (custom buttons of a catalog
// stay in the hidden toolbar): «Досьє» and «Створити договір» (docs/контрагенти/контрагенти.md, «Форма елемента»).
frappe.provide("beeone.form");
beeone.form.COMMANDS = beeone.form.COMMANDS || {};
beeone.form.COMMANDS.Counterparty = [
	{
		name: "dossier",
		label: __("Dossier"),
		icon: "list",
		show: (frm) => !frm.is_new() && !frm.doc.is_group,
		run: (frm) => frappe.set_route("query-report", "Counterparty Dossier", { counterparty: frm.doc.name }),
	},
	{
		name: "create_contract",
		label: __("Create Contract"),
		icon: "file-plus",
		show: (frm) => !frm.is_new() && !frm.doc.is_group,
		run: (frm) => frappe.new_doc("Counterparty Contract", { counterparty: frm.doc.name }),
	},
];

frappe.ui.form.on("Counterparty", {
	counterparty_kind(frm) {
		set_code_label(frm);
	},

	setup(frm) {
		// docs/контрагенти/контрагенти.md, «Форми»: these fields stay above the five tabs.
		const spec = beeone.form.auto_spec(frm.doctype);
		spec.header_fields = ["counterparty_name", "counterparty_kind", "is_customer", "is_supplier", "is_other_party"];
		beeone.form.LAYOUTS[frm.doctype] = spec;
		// Для групи — не вона сама; лише групи без позначки на видалення.
		frm.set_query("parent_counterparty", () => ({
			filters: { is_group: 1, deletion_mark: 0, name: ["!=", frm.doc.name || ""] },
		}));
		frm.set_query("main_contract", () => ({ filters: { counterparty: frm.doc.name, deletion_mark: 0 } }));
		frm.set_query("main_bank_account", () => ({ filters: { owner_type: "counterparty", owner: frm.doc.name, deletion_mark: 0 } }));
	},

	refresh(frm) {
		setTimeout(() => counterparty_overview(frm), 0);
		set_code_label(frm);
		// the code is always shown, read-only (docs/контрагенти/контрагенти.md); the platform form hides the catalog code
		frm.toggle_display("code", true);
		const own = { counterparty: frm.doc.name, deletion_mark: 0 };
		render_related(frm, "contracts_html", "Counterparty Contract", ["name", "contract_name"], "contract_name", own);
		render_related(frm, "contacts_html", "Contact Person", ["name", "contact_name"], "contact_name", own);
		render_related(frm, "accounts_html", "Bank Account", ["name"], "name", { owner_type: "counterparty", owner: frm.doc.name, deletion_mark: 0 });
		if (frm.is_new() || frm.doc.is_group) {
			return;
		}
		frm.add_custom_button(__("Dossier"), () =>
			frappe.set_route("query-report", "Counterparty Dossier", { counterparty: frm.doc.name })
		);
		frm.add_custom_button(__("Create Contract"), () =>
			frappe.new_doc("Counterparty Contract", { counterparty: frm.doc.name })
		);
		[
			["Customer Order", "Customer Order"],
			["Sales Invoice for Payment", "Invoice for Payment"],
			["Supplier Order", "Supplier Order"],
			["CRM Event", "Event"],
			["Cash Receipt", "Cash Receipt"],
		].forEach(([doctype, label]) => {
			frm.add_custom_button(
				__(label),
				() => frappe.new_doc(doctype, { counterparty: frm.doc.name }),
				__("Create Based On")
			);
		});
	},
});

// ---------------------------------------------------------------- огляд над полями
// Аватар, шлях групи, вид і ролі, коди (копіюються), телефон / email / адреса, команди; показники: винні нам, ми винні,
// бухоблік, кредитний ліміт, продажі 30 днів і 12 міс., закупівлі, остання угода. Праворуч — договори з сальдо, бухоблік,
// контактні особи, банківські рахунки; під полями — продажі й закупівлі по місяцях, товари і останні документи.
// Дані — beeone_app.counterparties.page.counterparty_catalog.counterparty_catalog.get_card (full=1).
const CP_API = "beeone_app.counterparties.page.counterparty_catalog.counterparty_catalog.";
const CP_KINDS = { legal_entity: "Юридична особа", individual: "Фізична особа", sole_proprietor: "ФОП" };

function counterparty_overview(frm) {
	if (!frm.bf_done || frm !== window.cur_frm) return;
	const $body = $(frm.layout.wrapper).find(".bf-body").first();
	if (!$body.length) return;
	if (!frm.cp_view || !$.contains(document, frm.cp_view.$hero[0])) {
		$body.find(".it-hero, .it-cols").remove();
		frm.cp_view = new CounterpartyView(frm, $body);
	}
	frm.cp_view.load();
}

class CounterpartyView {
	constructor(frm, $body) {
		this.frm = frm;
		this.O = beeone_app.overview;
		this.$hero = $(`<section class="bf-card it it-hero cp-hero"></section>`);
		this.$cols = $(`<div class="it it-cols"><div class="it-left"></div><div class="it-side"></div></div>`);
		const $own = $body.children();
		$body.prepend(this.$cols).prepend(this.$hero);
		this.$cols.find(".it-left").append($own);
		this.$hist = $(`<section class="bf-card it-hist"></section>`).appendTo(this.$cols.find(".it-left"));
		this.$side = this.$cols.find(".it-side");
		this.$hero.add(this.$cols).on("click", "[data-act]", (e) => this.act(e.currentTarget.dataset));
	}

	load() {
		const frm = this.frm;
		const key = `${frm.doc.name}|${frm.doc.modified}`;
		if (frm.is_new() || frm.doc.is_group) {
			this.key = key;
			this.data = null;
			return this.render();
		}
		if (this.key === key && this.data) return this.render();
		this.key = key;
		frappe.call({ method: CP_API + "get_card", args: { counterparty: frm.doc.name, full: 1 } }).then((r) => {
			if (this.key !== key) return;
			this.data = r.message;
			this.render();
		});
		this.render();
	}

	render() {
		const c = this.data;
		this.$hero.html(this.hero(this.frm.doc, c));
		this.$side.toggle(!!c).html(c ? this.side(c) : "");
		this.$hist.toggle(!!c).html(c ? this.history(c) : "");
		this.$cols.css("grid-template-columns", c ? "" : "minmax(0, 1fr)");
		if (c) this.charts(c);
	}

	hero(doc, c) {
		const O = this.O;
		const esc = O.esc;
		const kind = doc.counterparty_kind || "";
		const avatar = `<div class="it-photo"><div class="it-ph cp-av k-${esc(kind)}"><span class="ini">${esc(O.initials(doc.counterparty_name) || "?")}</span></div></div>`;
		const path = c && c.group_path.length ? c.group_path.map((g) => `<a data-act="group" data-g="${esc(g.name)}">${esc(g.title)}</a>`).join(" › ") : "";
		const chips = [];
		if (doc.deletion_mark) chips.push(`<span class="it-chip off">${__("Позначено на видалення")}</span>`);
		if (doc.is_group) chips.push(`<span class="it-chip">${__("Група")}</span>`);
		if (CP_KINDS[kind] && !doc.is_group) chips.push(`<span class="it-chip">${__(CP_KINDS[kind])}</span>`);
		if (doc.is_customer) chips.push(`<span class="it-chip cp-c">${__("Покупець")}</span>`);
		if (doc.is_supplier) chips.push(`<span class="it-chip cp-s">${__("Постачальник")}</span>`);
		if (doc.is_consignor) chips.push(`<span class="it-chip">${__("Комітент")}</span>`);
		if (doc.is_commission_agent) chips.push(`<span class="it-chip">${__("Комісіонер")}</span>`);
		if (doc.is_other_party) chips.push(`<span class="it-chip">${__("Інший")}</span>`);
		const copy = (label, v) => (v ? chips.push(`<span class="it-chip copy" data-act="copy" data-v="${esc(v)}" title="${__("Копіювати")}"><b>${label}</b>${esc(v)}</span>`) : null);
		copy(__("ЄДРПОУ"), doc.edrpou);
		copy(__("ІПН"), doc.itn);
		copy(__("Код"), doc.code);
		const contact = [
			doc.main_phone ? `<a href="tel:${esc(doc.main_phone.replace(/[^+\d]/g, ""))}">☎ ${esc(doc.main_phone)}</a>` : "",
			doc.main_email ? `<a href="mailto:${esc(doc.main_email)}">✉ ${esc(doc.main_email)}</a>` : "",
			doc.legal_address ? `<span>⌂ ${esc(doc.legal_address)}</span>` : "",
			c && c.responsible ? `<span>👤 ${esc(c.responsible)}</span>` : "",
		].filter(Boolean);
		const acts = doc.__islocal
			? ""
			: doc.is_group
			? `<div class="it-acts"><button class="it-btn" data-act="group" data-g="${esc(doc.name)}">${__("Відкрити в каталозі")}</button>
				<button class="it-btn" data-act="new_cp">＋ ${__("Контрагент у групі")}</button></div>`
			: `<div class="it-acts">
				${doc.is_customer ? `<button class="it-btn" data-act="new" data-dt="Customer Order">${__("Замовлення покупця")}</button>` : ""}
				${doc.is_supplier ? `<button class="it-btn" data-act="new" data-dt="Supplier Order">${__("Замовлення постачальнику")}</button>` : ""}
				<button class="it-btn" data-act="new" data-dt="Cash Receipt">${__("Прийняти оплату")}</button>
				<button class="it-btn" data-act="new_contract">＋ ${__("Договір")}</button>
				<button class="it-btn" data-act="dossier">${__("Досьє")}</button>
			</div>`;
		const id = `<div class="it-id">${path ? `<div class="it-path">${path}</div>` : ""}
			<div class="it-name">${esc(doc.counterparty_name || __("Новий контрагент"))}</div>
			${doc.full_name && doc.full_name !== doc.counterparty_name ? `<div class="it-full">${esc(doc.full_name)}</div>` : ""}
			<div class="it-chips">${chips.join("")}</div>
			${contact.length ? `<div class="cp-contact">${contact.join("")}</div>` : ""}${acts}</div>`;
		const right = c ? this.kpis(c) : doc.__islocal || doc.is_group ? "" : `<div class="it-kpis">${O.tile("&nbsp;", "…", "", "").repeat(8)}</div>`;
		return avatar + id + right;
	}

	kpis(c) {
		const O = this.O;
		const T = O.tile;
		const dash = `<span class="z">—</span>`;
		const money = (v) => (Math.abs(v || 0) < 0.005 ? dash : O.m(v));
		const diff = c.rights.ledger && Math.abs((c.acc_balance || 0) - c.balance) > 0.01;
		const used = c.credit_limit ? Math.round((Math.max(0, c.receivable) / c.credit_limit) * 100) : null;
		const days = c.last_deal ? Math.round((Date.now() - new Date(c.last_deal).getTime()) / 86400000) : null;
		return `<div class="it-kpis">${[
			T(__("Винні нам"), money(c.receivable), c.customer ? `${__("як покупець")} ${O.m(Math.max(0, c.customer.debt - c.customer.advance))}` : "", c.receivable > 0.005 ? "acc" : ""),
			T(__("Ми винні"), money(c.payable), c.supplier ? `${__("як постачальнику")} ${O.m(Math.max(0, c.supplier.debt - c.supplier.advance))}` : "", c.payable > 0.005 ? "warn" : ""),
			c.rights.ledger ? T(__("Бухоблік, сальдо"), money(c.acc_balance), diff ? `≠ ${__("взаєморозрах.")} ${O.m(c.balance)}` : __("збігається"), diff ? "bad" : "") : "",
			T(__("Кредитний ліміт"), c.credit_limit ? O.m(c.credit_limit) : dash, used == null ? __("не встановлено") : `${__("використано")} ${used}%`, used != null && used >= 100 ? "bad" : used > 80 ? "warn" : ""),
			c.sales_30 != null ? T(__("Продажі за 30 днів"), money(c.sales_30), "") : "",
			c.sales_year != null ? T(__("Продажі за 12 міс."), money(c.sales_year), "") : "",
			c.purchases_year != null ? T(__("Закупівлі за 12 міс."), money(c.purchases_year), "") : "",
			T(__("Остання угода"), c.last_deal ? O.d(c.last_deal) : dash, days == null ? "" : days === 0 ? __("сьогодні") : `${days} ${__("дн. тому")}`, days != null && days > 90 ? "warn" : ""),
		].join("")}</div>`;
	}

	side(c) {
		const O = this.O;
		const esc = O.esc;
		const money = (v) => (Math.abs(v || 0) < 0.005 ? `<span class="z">—</span>` : O.m(v));
		const contracts = c.contracts.length
			? `<table class="it-t"><tr><th>${__("Договір")}</th><th class="r">${__("Відстрочка")}</th><th class="r">${__("Сальдо")}</th></tr>${c.contracts
					.map(
						(k) =>
							`<tr><td class="el" title="${esc(k.contract_name)}"><a data-act="doc" data-dt="Counterparty Contract" data-dn="${esc(k.name)}" style="${k.expired ? "text-decoration:line-through" : ""}">${esc(
								k.contract_name || k.name
							)}</a>${k.credit_limit ? ` <span class="z">${__("ліміт")} ${O.m(k.credit_limit)}</span>` : ""}</td><td class="r z">${k.payment_term_days ? k.payment_term_days + " " + __("дн.") : "—"}</td><td class="r ${
								k.balance < 0 ? "rs" : "free"
							}">${money(k.balance)}</td></tr>`
					)
					.join("")}</table>`
			: `<div class="it-empty">${__("Договорів немає")}</div>`;
		let ledger = "";
		if (c.rights.ledger) {
			const diff = Math.round(((c.acc_balance || 0) - c.balance) * 100) / 100;
			ledger = `<section class="bf-card"><div class="it-sec"><h4>${__("Бухоблік")}</h4>${
				c.accounting.length
					? `<table class="it-t"><tr><th>${__("Рахунок")}</th><th class="r">${__("Дт − Кт")}</th></tr>${c.accounting
							.map((a) => `<tr><td>${esc(a.account)}</td><td class="r ${a.balance < 0 ? "rs" : "free"}">${O.m(a.balance)}</td></tr>`)
							.join("")}</table>`
					: `<div class="it-empty">${__("Немає сальдо на рахунках розрахунків")}</div>`
			}${
				diff
					? `<div class="it-alert">⚠ ${__("Бухоблік")} ${O.m(c.acc_balance)} ≠ ${__("взаєморозрахунки")} ${O.m(c.balance)}: ${__("різниця")} ${O.m(diff)}</div>`
					: c.balance || c.acc_balance
					? `<div class="it-ok">✓ ${__("Бухоблік збігається з взаєморозрахунками")}</div>`
					: ""
			}</div></section>`;
		}
		const contacts = c.contacts.length
			? `<table class="it-t">${c.contacts
					.map(
						(p) =>
							`<tr><td class="el"><a data-act="doc" data-dt="Contact Person" data-dn="${esc(p.name)}">${p.is_main ? "★ " : ""}${esc(p.contact_name)}</a>${p.position ? ` <span class="z">${esc(p.position)}</span>` : ""}</td><td class="r">${
								p.main_phone ? `<a href="tel:${esc(p.main_phone.replace(/[^+\d]/g, ""))}">${esc(p.main_phone)}</a>` : p.main_email ? `<a href="mailto:${esc(p.main_email)}">${esc(p.main_email)}</a>` : ""
							}</td></tr>`
					)
					.join("")}</table>`
			: `<div class="it-empty">${__("Контактних осіб немає")}</div>`;
		const banks = c.banks.length
			? `<table class="it-t">${c.banks
					.map(
						(b) =>
							`<tr><td class="el" style="${b.is_closed ? "text-decoration:line-through" : ""}"><a data-act="copy" data-v="${esc(b.iban || "")}" title="${__("Копіювати IBAN")}">${esc(b.iban || b.name)}</a></td><td class="r z">${esc(
								b.bank_title || ""
							)}</td></tr>`
					)
					.join("")}</table>`
			: `<div class="it-empty">${__("Рахунків немає")}</div>`;
		return `<section class="bf-card"><div class="it-sec"><h4>${__("Договори")}<a data-act="new_contract">＋ ${__("договір")}</a></h4>${contracts}</div></section>
			${ledger}
			<section class="bf-card"><div class="it-sec"><h4>${__("Контактні особи")}<a data-act="new_contact">＋ ${__("особа")}</a></h4>${contacts}</div>
			<div class="it-sec"><h4>${__("Банківські рахунки")}</h4>${banks}</div></section>`;
	}

	history(c) {
		const O = this.O;
		const esc = O.esc;
		const sum = (list) => (list || []).reduce((s, m) => s + m.amount, 0);
		const items = (list) =>
			list && list.length
				? `<table class="it-t">${list
						.map(
							(x) =>
								`<tr><td class="el"><a data-act="doc" data-dt="Item" data-dn="${esc(x.item)}" title="${esc(x.title)}">${esc(x.title)}</a></td><td class="r z">${O.n(x.qty)}</td><td class="r free">${O.m(x.amount)}</td></tr>`
						)
						.join("")}</table>`
				: `<div class="it-empty">${__("Немає")}</div>`;
		const blocks = [];
		if (c.rights.sales && (c.roles.customer || sum(c.sales_monthly)))
			blocks.push(`<div class="it-two">
				<div class="it-sec"><h4>${__("Продажі за 12 місяців")} <span style="text-transform:none;letter-spacing:0;font-weight:500">· ${O.m(sum(c.sales_monthly))}</span></h4><div class="it-chart" data-k="sales"></div></div>
				<div class="it-sec"><h4>${__("Що купує")} <span style="text-transform:none;letter-spacing:0;font-weight:500">· ${__("за рік")}</span></h4>${items(c.top_sold)}</div></div>`);
		if (c.rights.purchases && (c.roles.supplier || sum(c.purchases_monthly)))
			blocks.push(`<div class="it-two" style="border-top:1px solid var(--bf-line,#e4e7ec)">
				<div class="it-sec"><h4>${__("Закупівлі за 12 місяців")} <span style="text-transform:none;letter-spacing:0;font-weight:500">· ${O.m(sum(c.purchases_monthly))}</span></h4><div class="it-chart" data-k="purchases"></div></div>
				<div class="it-sec"><h4>${__("Що постачає")} <span style="text-transform:none;letter-spacing:0;font-weight:500">· ${__("за рік")}</span></h4>${items(c.top_bought)}</div></div>`);
		const docs = c.documents.length
			? `<table class="it-t"><tr><th>${__("Дата")}</th><th>${__("Документ")}</th><th class="r">${__("Сума")}</th></tr>${c.documents
					.map(
						(d) =>
							`<tr><td class="z">${O.d(d.date)}</td><td class="el"><a data-act="doc" data-dt="${esc(d.doctype)}" data-dn="${esc(d.name)}">${esc(__(d.doctype))} ${esc(d.name)}</a></td><td class="r ${
								d.amount < 0 ? "neg" : "pos"
							}" style="font-weight:600" title="${d.amount < 0 ? __("зменшує борг перед нами") : __("збільшує борг перед нами")}">${d.amount > 0 ? "+" : "−"}${O.m(Math.abs(d.amount))}</td></tr>`
					)
					.join("")}</table>`
			: `<div class="it-empty">${__("Документів ще не було")}</div>`;
		blocks.push(`<div class="it-sec" style="border-top:1px solid var(--bf-line,#e4e7ec)"><h4>${__("Останні документи розрахунків")}<a data-act="statement">${__("звірка ›")}</a></h4>${docs}</div>`);
		return blocks.join("");
	}

	charts(c) {
		const O = this.O;
		const draw = (k, list, label) => {
			const $c = this.$hist.find(`.it-chart[data-k="${k}"]`);
			if (!$c.length) return;
			const months = (list || []).map((m) => ({ month: m.month, value: m.amount, tip: `<b>${O.month_label(m.month)}</b> · ${O.m(m.amount)}` }));
			const short = (v) => (v >= 1e6 ? O.n(Math.round(v / 1e5) / 10) + " млн" : v >= 1e3 ? O.n(Math.round(v / 100) / 10) + " тис" : O.n(Math.round(v)));
			if (!O.bars($c, months, short, label)) $c.html(`<div class="it-empty">${__("За рік не було")}</div>`);
		};
		draw("sales", c.sales_monthly, __("Продажі за 12 місяців"));
		draw("purchases", c.purchases_monthly, __("Закупівлі за 12 місяців"));
	}

	act(d) {
		const frm = this.frm;
		if (d.act === "group") {
			frappe.route_options = { group: d.g };
			frappe.set_route("counterparty-catalog");
		} else if (d.act === "copy") {
			if (d.v) frappe.utils.copy_to_clipboard(d.v);
		} else if (d.act === "doc") frappe.set_route("Form", d.dt, d.dn);
		else if (d.act === "new") frappe.new_doc(d.dt, { counterparty: frm.doc.name });
		else if (d.act === "new_contract") frappe.new_doc("Counterparty Contract", { counterparty: frm.doc.name });
		else if (d.act === "new_contact") frappe.new_doc("Contact Person", { counterparty: frm.doc.name });
		else if (d.act === "new_cp") frappe.new_doc("Counterparty", { parent_counterparty: frm.doc.name });
		else if (d.act === "dossier") frappe.set_route("query-report", "Counterparty Dossier", { counterparty: frm.doc.name });
		else if (d.act === "statement") frappe.set_route("query-report", "Settlements By Documents", { counterparty: frm.doc.name });
	}
}
