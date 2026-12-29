// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Форма елемента контрагента (KNT-050): шапка — найменування, вид, ознаки.
// Вкладки (Основне, Договори, Контактні особи, Банківські рахунки, Додатково) — розмітка доктайпу й `CARD_TABS`.
// Кнопки: «Записати і закрити», «Досьє», «Створити на підставі», «Створити договір».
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
		run: (frm) => new_contract(frm),
	},
];

// ---------------------------------------------------------------- таблиці «Контактні особи» і «Банківські рахунки»
// Звичайні табличні частини картки (docs/контрагенти/контрагенти.md, «Таблиці «Контактні особи» і «Банківські рахунки»»): записуються
// разом з карткою. Дані лишаються в довідниках «Контактні особи» і «Банківські рахунки» (beeone_app.counterparties.card_rows), тому
// для платформи поля розрахункові; тут вони позначаються звичайними, щоб таблиці можна було редагувати.
const CARD_TABS = [
	{ key: "contacts", label: "Contact Persons", fields: [], tables: ["contact_rows"] },
	{ key: "accounts", label: "Bank Accounts", fields: [], tables: ["account_rows"] },
];
const CARD_ROWS = ["contact_rows", "account_rows"];
CARD_ROWS.forEach((field) => {
	const df = frappe.meta.docfield_map.Counterparty[field];
	if (df) df.is_virtual = 0;
});

function card_rows_refresh(frm) {
	if (frm.doc.is_group) return;
	const rights = (frm.doc.__onload || {}).card_rows || {};
	CARD_ROWS.forEach((field) => {
		const control = frm.fields_dict[field];
		if (!control || !control.grid) return;
		const r = rights[field] || { create: 1, write: 1, remove: 1 };
		const df = control.df;
		df.is_virtual = 0;
		df.read_only = r.write || r.create ? 0 : 1;
		df.cannot_add_rows = r.create ? 0 : 1;
		df.cannot_delete_rows = r.remove ? 0 : 1;
		control.grid.display_status = ""; // the first drawing, still as a computed field, left "Read" here and the control keeps to it
		control.refresh();
	});
}

const other_rows = (frm, row) => (frm.doc[row.parentfield] || []).filter((r) => r.name !== row.name);

// one row of the table is the main one
function single_main(frm, row) {
	if (!row.is_main) return;
	other_rows(frm, row).forEach((r) => r.is_main && frappe.model.set_value(r.doctype, r.name, "is_main", 0));
}

function open_record(row, doctype) {
	if (row.__islocal) return frappe.show_alert({ message: __("Спершу запишіть картку контрагента"), indicator: "orange" });
	return frappe.set_route("Form", doctype, row.name);
}

// «＋ особа», «＋ рахунок» of the panel at the right: a new row of the table
function add_card_row(frm, key) {
	const tab = CARD_TABS.find((t) => t.key === key);
	const grid = frm.fields_dict[tab.tables[0]].grid;
	beeone.form.show_group(frm, key);
	beeone.form.add_row(frm, grid);
	grid.wrapper[0].scrollIntoView({ block: "center" });
}

frappe.ui.form.on("Counterparty Contact Row", {
	contact_rows_add(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!other_rows(frm, row).length) frappe.model.set_value(cdt, cdn, "is_main", 1);
	},
	is_main: (frm, cdt, cdn) => single_main(frm, locals[cdt][cdn]),
	open_card: (frm, cdt, cdn) => open_record(locals[cdt][cdn], "Contact Person"),
});

frappe.ui.form.on("Counterparty Account Row", {
	account_rows_add(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		if (!other_rows(frm, row).length) frappe.model.set_value(cdt, cdn, "is_main", 1);
	},
	account_rows_remove(frm) {
		const main = frm.doc.main_bank_account;
		if (main && !(frm.doc.account_rows || []).some((r) => r.name === main)) frm.set_value("main_bank_account", null);
	},
	iban(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		const iban = (row.iban || "").replace(/\s+/g, "").toUpperCase();
		if (iban !== (row.iban || "")) return frappe.model.set_value(cdt, cdn, "iban", iban);
		if (!/^UA\d{2}[A-Z0-9]{25}$/.test(iban)) return;
		return frappe.xcall("beeone_app.counterparties.card_rows.bank_of", { iban }).then((bank) => {
			if (bank && locals[cdt][cdn] && row.iban === iban && row.bank !== bank) frappe.model.set_value(cdt, cdn, "bank", bank);
		});
	},
	is_closed(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "closing_date", row.is_closed ? row.closing_date || frappe.datetime.get_today() : null);
	},
	is_main(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		single_main(frm, row);
		// the field «Основний банківський рахунок» follows the table; a row not saved yet becomes main on the server
		const main = (frm.doc.account_rows || []).find((r) => r.is_main);
		const name = main && !main.__islocal ? main.name : null;
		if ((frm.doc.main_bank_account || null) !== name) frm.set_value("main_bank_account", name);
	},
	open_card: (frm, cdt, cdn) => open_record(locals[cdt][cdn], "Bank Account"),
});

frappe.ui.form.on("Counterparty", {
	main_bank_account(frm) {
		const main = frm.doc.main_bank_account;
		if (!main) return;
		(frm.doc.account_rows || []).forEach((r) => {
			const on = r.name === main ? 1 : 0;
			if (cint(r.is_main) !== on) frappe.model.set_value(r.doctype, r.name, "is_main", on);
		});
	},

	counterparty_kind(frm) {
		set_code_label(frm);
	},

	setup(frm) {
		// docs/контрагенти/контрагенти.md, «Форми»: these fields stay above the five tabs.
		const spec = beeone.form.auto_spec(frm.doctype);
		spec.header_fields = ["counterparty_name", "counterparty_kind", "is_customer", "is_supplier", "is_other_party"];
		// the table parts «Контактні особи» and «Банківські рахунки» stand in their own tabs, after «Договори»
		if (!spec.groups.some((g) => g.key === "contacts")) {
			const more = spec.groups.findIndex((g) => g.key === "more");
			spec.groups.splice(more < 0 ? spec.groups.length : more, 0, ...CARD_TABS);
		}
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
		contracts_tab(frm);
		card_rows_refresh(frm);
		if (frm.is_new() || frm.doc.is_group) {
			return;
		}
		frm.add_custom_button(__("Dossier"), () =>
			frappe.set_route("query-report", "Counterparty Dossier", { counterparty: frm.doc.name })
		);
		frm.add_custom_button(__("Create Contract"), () => new_contract(frm));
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

// ---------------------------------------------------------------- вкладка «Договори»
// Список договорів контрагента: створити, відкрити, зробити основним, видалити — не виходячи з картки
// (docs/контрагенти/контрагенти.md, «Вкладка «Договори»»). Дані й правила — beeone_app.counterparties.contract_card.
const CC_API = "beeone_app.counterparties.contract_card.";
const CC_KINDS = {
	with_customer: "З покупцем",
	with_supplier: "З постачальником",
	with_commission_agent: "З комісіонером",
	with_consignor: "З комітентом",
	other: "Інше",
};

function contracts_tab(frm) {
	const field = frm.fields_dict.contracts_html;
	if (!field || frm.doc.is_group) return;
	let $box = field.$wrapper.children(".cp-contracts");
	if (!$box.length) {
		field.$wrapper.html(`<div class="cp-contracts it"></div>`);
		$box = field.$wrapper.children(".cp-contracts");
		$box.on("click", "[data-cc]", (e) => {
			e.preventDefault();
			contract_action(frm, $box, e.currentTarget.dataset);
		});
	}
	// the form of a contract, open in another window, asks the lists of its counterparty to reload (counterparty_contract.js)
	if ($box.attr("data-counterparty") !== frm.doc.name) $box.removeData(["list", "main", "marked"]);
	$box.attr("data-counterparty", frm.doc.name).off("contracts-changed").on("contracts-changed", () => contracts_changed(frm));
	load_contracts(frm, $box);
}

function load_contracts(frm, $box) {
	const name = frm.doc.name;
	if (frm.is_new()) {
		$box.removeData("list");
		return draw_contracts(frm, $box);
	}
	return frappe.xcall(CC_API + "get_list", { counterparty: name }).then((list) => {
		if (frm.doc.name !== name) return;
		$box.data("list", list);
		// the server chose another main contract (the first one created, the main one removed): not a change of the user,
		// but his own unsaved choice in the field stays
		const was = $box.data("main");
		const now = list.main_contract || null;
		if (was === undefined || was === (frm.doc.main_contract || null)) {
			frm.doc.main_contract = now;
			frm.refresh_field("main_contract");
		}
		$box.data("main", now);
		draw_contracts(frm, $box);
	});
}

// After a change made from the card: the list of the tab, the main contract and the panel at the right.
function contracts_changed(frm) {
	const $box = frm.fields_dict.contracts_html.$wrapper.children(".cp-contracts");
	return load_contracts(frm, $box).then(() => {
		if (frm.cp_view) {
			frm.cp_view.key = null;
			frm.cp_view.load();
		}
	});
}

function draw_contracts(frm, $box) {
	const esc = frappe.utils.escape_html;
	const list = $box.data("list") || { rows: [], can_create: true };
	const show_marked = !!$box.data("marked");
	const marked = list.rows.filter((r) => r.deletion_mark).length;
	const rows = list.rows.filter((r) => show_marked || !r.deletion_mark);
	const btn = (cc, r, icon, label) =>
		`<button type="button" class="cp-ic" data-cc="${cc}" data-name="${esc(r.name)}" title="${label}" aria-label="${label}">${icon}</button>`;
	const line = (r) => {
		const about = [
			__(CC_KINDS[r.contract_kind] || ""),
			list.several_organizations ? r.organization_title : "",
			r.settlement_currency,
			r.valid_until ? `${__("до")} ${frappe.datetime.str_to_user(r.valid_until)}` : "",
			r.payment_term_days ? `${__("відстрочка")} ${r.payment_term_days} ${__("дн.")}` : "",
		].filter(Boolean);
		const tags = [
			r.is_main ? `<span class="it-chip cp-c">${__("Основний")}</span>` : "",
			r.expired ? `<span class="it-chip off">${__("Закінчився")}</span>` : "",
			r.deletion_mark ? `<span class="it-chip off">${__("Позначено на видалення")}</span>` : "",
		].join("");
		const actions = r.deletion_mark
			? list.can_write ? btn("restore", r, "↺", __("Зняти позначку на видалення")) : ""
			: (list.can_set_main && !r.is_main ? btn("main", r, "☆", __("Зробити основним")) : "") +
			  (list.can_write ? btn("remove", r, "✕", __("Видалити договір")) : "");
		return `<div class="cp-row${r.deletion_mark ? " off" : ""}">
			<div class="cp-row-t"><a href="#" data-cc="open" data-name="${esc(r.name)}">${esc(r.contract_name || r.name)}</a>${tags}
				<div class="cp-row-s">${about.map((x) => esc(x)).join(" · ")}</div></div>
			<div class="cp-row-b" title="${__("Сальдо")}">${Math.abs(r.balance || 0) < 0.005 ? "" : beeone_app.overview.m(r.balance)}</div>
			<div class="cp-row-a">${actions}</div></div>`;
	};
	$box.html(`<div class="cp-bar">
			${list.can_create ? `<button type="button" class="it-btn" data-cc="new">＋ ${__("Договір")}</button>` : ""}
			${marked ? `<a href="#" data-cc="marked">${show_marked ? __("Сховати позначені на видалення") : `${__("Позначені на видалення")}: ${marked}`}</a>` : ""}
		</div>
		${rows.length ? rows.map(line).join("") : `<div class="it-empty">${__("Договорів немає")}</div>`}`);
}

function contract_action(frm, $box, d) {
	const row = (($box.data("list") || {}).rows || []).find((r) => r.name === d.name) || {};
	const call = (method, args) => frappe.xcall(CC_API + method, { contract: d.name, ...args }).then(() => contracts_changed(frm));
	if (d.cc === "new") return new_contract(frm);
	if (d.cc === "open") return frappe.set_route("Form", "Counterparty Contract", d.name);
	if (d.cc === "main") return call("set_main");
	if (d.cc === "restore") return call("restore");
	if (d.cc === "marked") {
		$box.data("marked", !$box.data("marked"));
		return draw_contracts(frm, $box);
	}
	if (d.cc !== "remove") return;
	const title = frappe.utils.escape_html(row.contract_name || d.name);
	frappe.xcall(CC_API + "removal", { contract: d.name }).then((plan) => {
		let text = __("Видалити договір „{0}“? Повернути його буде неможливо.", [title]);
		if (plan.action === "mark") {
			text = plan.used_in
				? __("Договір „{0}“ використовується ({1}), тому видалити його зовсім не можна. Позначити на видалення? У нових документах він не пропонуватиметься, старі не зміняться.", [title, frappe.utils.escape_html(plan.used_in.join(" "))])
				: __("Позначити договір „{0}“ на видалення? У нових документах він не пропонуватиметься.", [title]);
		}
		frappe.confirm(text, () => call("remove", { action: plan.action }));
	});
}

// The dialog over the card; a card that is not saved yet is saved first: the contract needs its owner.
async function new_contract(frm) {
	if (frm.is_new()) {
		await frm.save();
		if (frm.is_new()) return;
	}
	const cp = frm.doc.name;
	const info = await frappe.xcall(CC_API + "new_values", { counterparty: cp });
	const v = info.values;
	const dialog = new frappe.ui.Dialog({
		title: `${__("Новий договір")}: ${frm.doc.counterparty_name}`,
		fields: [
			{ fieldname: "contract_kind", fieldtype: "Select", label: __("Вид договору"), reqd: 1, default: v.contract_kind,
				options: info.kinds.map((k) => ({ value: k, label: __(CC_KINDS[k]) })) },
			{ fieldname: "contract_number", fieldtype: "Data", label: __("Номер договору") },
			{ fieldtype: "Column Break" },
			{ fieldname: "contract_date", fieldtype: "Date", label: __("Дата договору"), reqd: 1, default: v.contract_date },
			{ fieldname: "valid_until", fieldtype: "Date", label: __("Дійсний до") },
			{ fieldtype: "Section Break" },
			{ fieldname: "organization", fieldtype: "Link", options: "Organization", label: __("Організація"), reqd: 1, default: v.organization,
				hidden: info.show_organization ? 0 : 1, get_query: () => ({ filters: { deletion_mark: 0 } }) },
			{ fieldname: "settlement_currency", fieldtype: "Link", options: "Currency", label: __("Валюта розрахунків"), reqd: 1,
				default: v.settlement_currency, hidden: info.show_currency ? 0 : 1 },
			{ fieldname: "payment_terms", fieldtype: "Link", options: "Payment Terms", label: __("Умови оплати") },
			{ fieldname: "contract_name", fieldtype: "Data", label: __("Найменування"),
				description: __("Якщо не заповнити, буде «Договір № … від …»") },
		],
		primary_action_label: __("Створити"),
		primary_action(values) {
			dialog.disable_primary_action();
			frappe.xcall(CC_API + "create", { counterparty: cp, values })
				.then(() => {
					dialog.hide();
					frappe.show_alert({ message: __("Договір створено"), indicator: "green" });
					return contracts_changed(frm);
				})
				.finally(() => dialog.enable_primary_action());
		},
		secondary_action_label: __("Повна форма"),
		secondary_action() {
			const values = dialog.get_values(true) || {};
			dialog.hide();
			frappe.new_doc("Counterparty Contract", { ...values, counterparty: cp });
		},
	});
	dialog.show();
}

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
		const rights = (this.frm.doc.__onload || {}).card_rows || {};
		const writable = (this.frm.perm[0] || {}).write;
		const add = (key, field, label) => (writable && (rights[field] || {}).create ? `<a data-act="new_row" data-key="${key}">＋ ${label}</a>` : "");
		return `<section class="bf-card"><div class="it-sec"><h4>${__("Договори")}<a data-act="new_contract">＋ ${__("договір")}</a></h4>${contracts}</div></section>
			${ledger}
			<section class="bf-card"><div class="it-sec"><h4>${__("Контактні особи")}${add("contacts", "contact_rows", __("особа"))}</h4>${contacts}</div>
			<div class="it-sec"><h4>${__("Банківські рахунки")}${add("accounts", "account_rows", __("рахунок"))}</h4>${banks}</div></section>`;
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
		else if (d.act === "new_contract") new_contract(frm);
		else if (d.act === "new_row") add_card_row(frm, d.key);
		else if (d.act === "new_cp") frappe.new_doc("Counterparty", { parent_counterparty: frm.doc.name });
		else if (d.act === "dossier") frappe.set_route("query-report", "Counterparty Dossier", { counterparty: frm.doc.name });
		else if (d.act === "statement") frappe.set_route("query-report", "Settlements By Documents", { counterparty: frm.doc.name });
	}
}
