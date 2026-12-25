// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// The page «Виставити рахунок» (mode «ФОП», docs/фоп/режим-фоп.md §6.5): an invoice for a client on one screen — the form
// on the left, the invoice as the client will see it on the right, live. After «Створити» the same place offers the next
// steps: send by e-mail, copy the link, make the act, a new invoice.
// The page keeps no data: beeone_app.sales.fop_invoice makes the invoice, sends it, gives the link and makes the act.
// The form can be filled from a JS object: `cur_page.page.fop_invoice.fill({counterparty, rows, currency, no_vat})`
// (the AI assistant uses it); `get_data()` returns what the screen holds.
frappe.pages["fop-invoice"].on_page_load = function (wrapper) {
	const API = "beeone_app.sales.fop_invoice.";
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Виставити рахунок"), single_column: true });
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const icon = (name) => (window.beeone && beeone.ui ? beeone.ui.icon(name) : "");
	const SYMBOL = { UAH: "₴", USD: "$", EUR: "€", PLN: "zł", GBP: "£" };
	const num = (v) => new Intl.NumberFormat("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v || 0);
	const money = (v, cur) => (cur && cur !== "UAH" ? `${SYMBOL[cur] || cur} ${num(v)}` : `${num(v)} ₴`);
	const call = (method, args) => frappe.call({ method: API + method, args: args || {}, freeze: true }).then((r) => r.message);
	const today = () => frappe.datetime.str_to_user(frappe.datetime.get_today());

	const root = $(`<div class="fop-ui fop-inv">
		<div class="fop-inv-form">
			<div class="fop-seg fop-kind"></div>
			<section class="fop-step" data-step="client">
				<h3><i>1</i>Кому</h3>
				<div class="fop-client"></div>
			</section>
			<section class="fop-step" data-step="rows">
				<h3><i>2</i>За що</h3>
				<div class="fop-lines"></div>
				<button class="fop-add-line" type="button">${icon("plus")}<span>Додати послугу</span></button>
				<datalist id="fop-inv-services"></datalist>
			</section>
			<section class="fop-step" data-step="pay">
				<h3><i>3</i>Куди платити</h3>
				<div class="fop-seg fop-currency"></div>
				<div class="fop-account"></div>
			</section>
		</div>
		<aside class="fop-inv-side">
			<div class="fop-paper"></div>
			<div class="fop-inv-cta"></div>
		</aside>
	</div>`).appendTo($(page.body));

	const S = { kind: "invoice", defaults: {}, org_title: "", client: null, new_client: null, currency: "UAH", no_vat: 1, rows: [], invoice: null, sent: null, link: null, acts: {}, act_from: null };
	const total = () => S.rows.reduce((s, r) => s + (r.qty || 0) * (r.price || 0), 0);

	// ------------------------------------------------------------------ 1. the client
	let search_timer = null;
	function render_client() {
		const box = root.find(".fop-client").empty();
		if (S.client) {
			box.html(`<div class="fop-picked"><span class="fop-ava">${esc(ini(S.client.counterparty_name))}</span>
				<div><b>${esc(S.client.counterparty_name)}</b><small>${esc([S.client.edrpou || S.client.itn ? "код " + (S.client.edrpou || S.client.itn) : "", S.client.main_email].filter(Boolean).join(" · "))}</small></div>
				<button class="fop-link" type="button" data-act="change">Змінити</button></div>`);
			box.find('[data-act="change"]').on("click", () => { S.client = null; render_client(); paint(); box.find("input").trigger("focus"); });
			return;
		}
		if (S.new_client) {
			const c = S.new_client;
			box.html(`<div class="fop-newclient"><div class="fop-newclient-h"><b>Новий клієнт</b><button class="fop-link" type="button" data-act="back">Шукати серед існуючих</button></div>
				<label class="fop-field"><span>Назва або ПІБ</span><input data-f="name" value="${esc(c.name)}" placeholder="ТОВ «Ромашка»"></label>
				<div class="fop-two"><label class="fop-field"><span>ЄДРПОУ / РНОКПП</span><input data-f="code" inputmode="numeric" value="${esc(c.code)}"></label>
				<label class="fop-field"><span>Пошта для рахунку</span><input data-f="email" type="email" value="${esc(c.email)}" placeholder="buh@client.ua"></label></div></div>`);
			box.find("input").on("input", function () { c[this.dataset.f] = this.value; paint(); });
			box.find('[data-act="back"]').on("click", () => { S.new_client = null; render_client(); paint(); });
			box.find('[data-f="name"]').trigger("focus");
			return;
		}
		box.html(`<div class="fop-search">${icon("search")}<input type="text" autocomplete="off" placeholder="Назва клієнта або ЄДРПОУ / РНОКПП"></div><div class="fop-suggest"></div>`);
		const input = box.find("input");
		const list = box.find(".fop-suggest");
		const show = (items, text) => {
			list.html(items.map((c, i) => `<button type="button" data-i="${i}"><span class="fop-ava">${esc(ini(c.counterparty_name))}</span>
				<span><b>${esc(c.counterparty_name)}</b><small>${esc(c.edrpou || c.itn || "")}</small></span></button>`).join("") +
				`<button type="button" data-new="1" class="is-new">${icon("plus")}<span><b>${text ? `Новий клієнт «${esc(text)}»` : "Новий клієнт"}</b><small>Додати без довідників</small></span></button>`);
			list.find("[data-i]").on("mousedown", function (e) { e.preventDefault(); pick(items[+this.dataset.i]); });
			list.find("[data-new]").on("mousedown", (e) => {
				e.preventDefault();
				const digits = /^\d{8,10}$/.test(text);
				S.new_client = { name: digits ? "" : text, code: digits ? text : "", email: "" };
				render_client(); paint();
			});
			list.addClass("is-open");
		};
		const recent = () => frappe.db.get_list("Counterparty", { fields: ["name", "counterparty_name", "edrpou", "itn", "main_email"],
			filters: { is_group: 0, deletion_mark: 0 }, order_by: "modified desc", limit: 5 }).then((r) => show(r || [], ""));
		input.on("focus", () => (input.val().trim() ? input.trigger("input") : recent()));
		input.on("blur", () => setTimeout(() => list.removeClass("is-open"), 150));
		input.on("input", () => {
			clearTimeout(search_timer);
			const text = input.val().trim();
			if (!text) return recent();
			search_timer = setTimeout(() => frappe.call({ method: API + "find_counterparties", args: { text } }).then((r) => show(r.message || [], text)), 200);
		});
	}
	function pick(c) { S.client = c; S.new_client = null; render_client(); paint(); }
	const ini = (name) => String(name || "?").replace(/^(ТОВ|ФОП|ПП|ПрАТ|АТ)\s*/i, "").replace(/[«»"']/g, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();

	// ------------------------------------------------------------------ 2. the lines
	function render_rows() {
		const box = root.find(".fop-lines").empty();
		S.rows.forEach((row, i) => {
			const line = $(`<div class="fop-line">
				<label class="fop-field fop-line-name"><span>Послуга</span><input data-f="service" list="fop-inv-services" placeholder="Розробка сайту, консультація…" value="${esc(row.service || "")}"></label>
				<label class="fop-field fop-line-qty"><span>К-сть</span><input data-f="qty" type="number" inputmode="decimal" min="0" step="any" value="${row.qty || ""}"></label>
				<label class="fop-field fop-line-price"><span>Ціна</span><input data-f="price" type="number" inputmode="decimal" min="0" step="any" placeholder="0,00" value="${row.price || ""}"></label>
				<div class="fop-line-sum"><span>Сума</span><b></b></div>
				<button class="fop-line-del" type="button" title="Прибрати">${icon("x")}</button></div>`).appendTo(box);
			const sum = () => line.find(".fop-line-sum b").text(money((row.qty || 0) * (row.price || 0), S.currency));
			sum();
			line.find("input").on("input", function () {
				const f = this.dataset.f;
				row[f] = f === "service" ? this.value : parseFloat(String(this.value).replace(",", ".")) || 0;
				sum(); paint();
			});
			line.find(".fop-line-del").toggle(S.rows.length > 1).on("click", () => { S.rows.splice(i, 1); render_rows(); paint(); });
		});
	}
	root.find(".fop-add-line").on("click", () => {
		S.rows.push({ qty: 1, price: 0 });
		render_rows(); paint();
		root.find(".fop-line:last input:first").trigger("focus");
	});

	// ------------------------------------------------------------------ 3. the currency and the account
	function render_pay() {
		const list = S.defaults.currencies && S.defaults.currencies.length ? S.defaults.currencies : [S.currency];
		root.find(".fop-currency").html(list.map((c) => `<button type="button" data-c="${esc(c)}" class="${c === S.currency ? "is-on" : ""}">${esc(SYMBOL[c] || "")} ${esc(c)}</button>`).join(""))
			.toggle(list.length > 1)
			.find("button").on("click", function () { S.currency = this.dataset.c; render_pay(); render_rows(); paint(); });
		const acc = (S.defaults.accounts || []).find((a) => a.currency === S.currency);
		root.find(".fop-account").html(acc
			? `<div class="fop-acc">${icon("landmark")}<div><small>Рахунок для оплати · ${esc(S.currency)}</small><b>${esc(group4(acc.iban))}</b></div><span class="fop-chip is-good">Без ПДВ</span></div>`
			: `<div class="fop-acc is-warn">${icon("alert")}<div><b>Немає рахунку в ${esc(S.currency)}</b><small>Додайте його в «Налаштування → Організація»</small></div></div>`);
	}
	const group4 = (iban) => String(iban || "").replace(/\s+/g, "").replace(/(.{4})/g, "$1 ").trim();

	// ------------------------------------------------------------------ the preview and the actions
	// the kind of the document of the page: «Рахунок» (invoice) or «Акт» (act of the works done), the same form
	const KIND = {
		invoice: { title: "Рахунок на оплату", one: "Рахунок", create: "Створити рахунок", made: "Рахунок створено", sum: "До сплати",
			doctype: "Sales Invoice for Payment", api: "", send: "send_invoice", link: "share_link", page_title: "Виставити рахунок", mine: "Мої рахунки" },
		act: { title: "Акт виконаних робіт", one: "Акт", create: "Створити акт", made: "Акт створено", sum: "Разом виконано робіт",
			doctype: "Service Act", api: "beeone_app.sales.fop_act.", send: "send_act", link: "share_link", page_title: "Скласти акт", mine: "Мої акти" },
	};
	const K = () => KIND[S.kind];
	const no = (n) => String(n).replace(/^0+/, "");
	const kcall = (method, args) => (K().api
		? frappe.call({ method: K().api + method, args: args || {}, freeze: true }).then((r) => r.message)
		: call(method, args));

	function render_kind() {
		root.find(".fop-kind").html(Object.entries(KIND).map(([k, v]) => `<button type="button" data-k="${k}" class="${k === S.kind ? "is-on" : ""}">${v.one}</button>`).join(""))
			.find("button").on("click", function () { if (!S.invoice) { S.kind = this.dataset.k; page.set_title(K().page_title); render_all(); } });
		root.find('[data-step="pay"] h3').html(`<i>3</i>${S.kind === "act" ? "Валюта" : "Куди платити"}`);
		root.toggleClass("is-act", S.kind === "act");
	}

	function paint() {
		const client = S.client ? S.client.counterparty_name : S.new_client && S.new_client.name;
		const rows = S.rows.filter((r) => r.service || r.price);
		const acc = (S.defaults.accounts || []).find((a) => a.currency === S.currency);
		const inv = S.invoice;
		const act = S.kind === "act";
		root.find(".fop-paper").toggleClass("is-act", act).html(`
			<div class="fop-paper-h"><div><small>${K().title}</small><b>${inv ? "№ " + esc(no(inv.number)) : "Новий"}</b></div>
				${inv ? `<span class="fop-chip is-${inv.status === "Оплачений" || act ? "good" : "plan"}">${esc(inv.status)}</span>` : `<span class="fop-muted">${esc(today())}</span>`}</div>
			<div class="fop-paper-parties"><div><small>${act ? "Виконавець" : "Від"}</small><b>${esc(S.org_title)}</b></div><div><small>${act ? "Замовник" : "Кому"}</small><b class="${client ? "" : "is-ghost"}">${esc(client || "Оберіть клієнта")}</b></div></div>
			<table class="fop-paper-rows"><tbody>${rows.length ? rows.map((r) => `<tr><td>${esc(r.service || "Послуга")}<small>${esc(String(r.qty || 0))} × ${esc(money(r.price, S.currency))}</small></td><td>${esc(money((r.qty || 0) * (r.price || 0), S.currency))}</td></tr>`).join("")
				: '<tr><td class="is-ghost">Додайте послугу</td><td></td></tr>'}</tbody></table>
			<div class="fop-paper-total"><span>${K().sum}</span><b>${esc(money(total(), S.currency))}</b></div>
			<div class="fop-paper-foot">${act ? "Роботи виконано в повному обсязі, сторони претензій не мають." : acc ? `IBAN ${esc(group4(acc.iban))}` : ""}<br>Без ПДВ · платник єдиного податку</div>
			${act ? '<div class="fop-paper-signs"><span>Виконавець ________</span><span>Замовник ________</span></div>' : ""}`);
		const cta = root.find(".fop-inv-cta");
		if (!inv) {
			const ready = !!client && rows.length && total() > 0;
			cta.html(`<button class="fop-btn fop-btn--primary fop-btn--lg fop-btn--block" data-act="create" ${ready ? "" : "disabled"}>${icon("check")}<span>${K().create}${total() > 0 ? " · " + esc(money(total(), S.currency)) : ""}</span></button>
				<p class="fop-muted fop-cta-hint">${ready ? "Після створення — надішліть клієнту або скопіюйте посилання" : !client ? "Оберіть клієнта" : "Вкажіть послугу та ціну"}</p>`);
		} else {
			// T-3100: the act made from this invoice is confirmed on the screen with the way to it, not by a vanishing alert
			const made = S.acts[inv.name];
			const from = act && S.act_from ? S.act_from : null;
			const confirm = from ? `<div class="fop-success is-act" data-fop-act-made="1">${icon("check")}<div><b>Акт № ${esc(no(inv.number))} створено за рахунком № ${esc(no(from.number))}</b>
					<span>Він проведений і є в «Мої акти». <button class="fop-link" type="button" data-act="acts">Мої акти</button> · <button class="fop-link" type="button" data-act="to_invoice">До рахунку</button></span></div></div>` : "";
			cta.html(`${confirm}<div class="fop-success">${icon("check")}<div><b>${inv.date ? `${K().one} від ` + esc(frappe.datetime.str_to_user(inv.date)) : K().made}</b><span>${inv.status === "Оплачений" ? "Клієнт оплатив" : "Що далі?"}</span></div></div>
				<div class="fop-next">
					<button class="fop-btn fop-btn--primary" data-act="send">${icon("inbox")}<span>${S.sent ? "Надіслано" : "Надіслати на пошту"}</span></button>
					<button class="fop-btn" data-act="link">${icon("link")}<span>${S.link ? "Скопійовано" : "Посилання"}</span></button>
					<button class="fop-btn" data-act="print">${icon("printer")}<span>PDF</span></button>
					${act ? "" : made ? `<button class="fop-btn" data-act="open_act">${icon("file")}<span>Акт № ${esc(no(made.number))} · відкрити</span></button>` : `<button class="fop-btn" data-act="act">${icon("file")}<span>Акт</span></button>`}
				</div>
				${S.link ? `<input class="fop-linkbox" readonly value="${esc(S.link)}">` : ""}
				<button class="fop-link fop-new" data-act="new">${icon("plus")} ${act ? "Новий акт" : "Новий рахунок"}</button>`);
		}
		cta.find("[data-act]").on("click", function () { ACTIONS[this.dataset.act](); });
		cta.find(".fop-linkbox").on("focus", function () { this.select(); });
	}

	function show_doc(state, kind) {
		S.kind = kind;
		S.client = state.client || S.client;
		S.new_client = null;
		S.currency = state.currency;
		S.rows = state.rows && state.rows.length ? state.rows : S.rows;
		S.invoice = state;
		S.sent = S.link = null;
		if (!(kind === "act" && S.act_from && S.act_from.act === state.name)) S.act_from = null;
		page.set_title(`${K().one} № ${no(state.number)}`);
		root.addClass("is-done");
		render_all();
	}

	const need = () => (S.invoice ? false : (frappe.msgprint(__("Спершу створіть документ")), true));
	const ACTIONS = {
		create() {
			kcall(S.kind === "act" ? "create_act" : "create_invoice", { data: data() }).then((state) => {
				if (!state) return;
				const kind = S.kind;
				if (kind === "invoice") return call("get_invoice", { name: state.name }).then((full) => { show_doc(full, kind); frappe.show_alert({ message: K().made, indicator: "green" }); });
				show_doc(state, kind);
				frappe.show_alert({ message: K().made, indicator: "green" });
			});
		},
		send() {
			if (need()) return;
			frappe.prompt({ fieldname: "recipient", label: __("Пошта клієнта"), fieldtype: "Data", options: "Email", default: S.invoice.email || (S.new_client && S.new_client.email), reqd: 1 }, (v) => {
				kcall(K().send, { name: S.invoice.name, recipient: v.recipient }).then((r) => {
					if (!r) return;
					S.sent = r.recipient;
					paint();
					frappe.show_alert({ message: __("{0} надіслано на {1}", [K().one, r.recipient]), indicator: "green" });
				});
			}, __("Надіслати"), __("Надіслати"));
		},
		link() {
			if (need()) return;
			kcall(K().link, { name: S.invoice.name }).then((url) => {
				if (!url) return;
				S.link = url;
				if (navigator.clipboard) navigator.clipboard.writeText(url).catch(() => {});
				paint();
				frappe.show_alert({ message: __("Посилання скопійовано — клієнт відкриє документ без входу"), indicator: "green" });
			});
		},
		print() {
			if (need()) return;
			window.open(`/printview?doctype=${encodeURIComponent(K().doctype)}&name=${encodeURIComponent(S.invoice.name)}&trigger_print=0`);
		},
		act() {
			if (need()) return;
			frappe.call({ method: "beeone_app.sales.fop_act.from_invoice", args: { name: S.invoice.name }, freeze: true }).then((r) => {
				if (!r.message) return;
				const from = { name: S.invoice.name, number: S.invoice.number, act: r.message.name };
				S.acts[from.name] = { name: r.message.name, number: r.message.number };
				show_doc(r.message, "act");
				S.act_from = from;
				paint();
				frappe.show_alert({ message: __("Акт № {0} створено за рахунком № {1}", [no(r.message.number), no(from.number)]), indicator: "green" });
			});
		},
		open_act() { if (!need()) open_act(S.acts[S.invoice.name].name); },
		acts() { my_docs("act"); },
		to_invoice() { if (S.act_from) open_invoice(S.act_from.name); },
		new() {
			Object.assign(S, { client: null, new_client: null, invoice: null, sent: null, link: null, rows: [{ qty: 1, price: 0 }] });
			page.set_title(K().page_title);
			root.removeClass("is-done");
			render_all();
		},
	};

	function data() {
		const c = S.new_client;
		return {
			counterparty: S.client ? S.client.name : null,
			new_counterparty: S.client ? null : c && { name: c.name, code: c.code, email: c.email },
			currency: S.currency,
			no_vat: S.no_vat ? 1 : 0,
			rows: S.rows.filter((r) => r.service || r.item),
		};
	}

	function fill(values) {
		values = values || {};
		if (values.currency) S.currency = values.currency;
		if (values.no_vat !== undefined) S.no_vat = values.no_vat ? 1 : 0;
		if (values.new_counterparty) S.new_client = { name: values.new_counterparty.name || "", code: values.new_counterparty.code || "", email: values.new_counterparty.email || "" };
		if (values.rows) S.rows = values.rows.map((r) => Object.assign({}, r));
		const done = () => render_all();
		if (values.counterparty)
			frappe.db.get_value("Counterparty", values.counterparty, ["counterparty_name", "edrpou", "itn", "main_email"]).then((r) => {
				S.client = Object.assign({ name: values.counterparty }, r.message || {});
				S.new_client = null;
				done();
			});
		else done();
	}

	function render_all() { render_kind(); render_client(); render_rows(); render_pay(); paint(); }

	// an invoice made earlier (?name= or route options from the home screen): shown as after «Створити»
	function open_invoice(name) {
		call("get_invoice", { name }).then((inv) => inv && show_doc(inv, "invoice"));
	}

	function open_act(name) {
		frappe.call({ method: "beeone_app.sales.fop_act.get_act", args: { name } }).then((r) => r.message && show_doc(r.message, "act"));
	}

	function my_docs(kind) {
		const method = kind === "act" ? "beeone_app.sales.fop_act.get_acts" : "beeone_app.company.fop_home.get_invoices";
		frappe.xcall(method).then((list) => {
			const d = new frappe.ui.Dialog({ title: KIND[kind].mine });
			const tone = (s) => (/^оплачен|^складено/i.test(s) ? "good" : /частк/i.test(s) ? "warn" : /простроч/i.test(s) ? "bad" : "plan");
			$(d.body).html(`<div class="fop-ui"><ul class="fop-feed is-click">${(list || []).map((r, i) => `<li data-i="${i}"><span class="fop-ava">${icon(kind === "act" ? "file" : "receipt")}</span>
				<span class="fop-li-main"><b>${esc(r.client)}</b><small>№ ${esc(no(r.number))} · ${esc(frappe.datetime.str_to_user(r.date))}</small></span>
				<span class="fop-li-end"><b>${esc(money(r.amount, r.currency))}</b><span class="fop-chip is-${tone(r.status)}">${esc(r.status)}</span></span></li>`).join("")
				|| `<p class="fop-muted">${kind === "act" ? "Актів" : "Рахунків"} ще немає</p>`}</ul></div>`);
			$(d.body).find("[data-i]").on("click", function () { d.hide(); (kind === "act" ? open_act : open_invoice)(list[+this.dataset.i].name); });
			d.show();
		});
	}
	page.set_secondary_action(__("Мої рахунки"), () => my_docs("invoice"));
	page.add_inner_button(__("Мої акти"), () => my_docs("act"));

	// route options (the home screen, the menu, a link to the accounting form of the mode): which document to show
	let ready = false;
	function apply_options(first) {
		if (!ready) return;
		const opts = frappe.route_options || {};
		const name = opts.name || (first && frappe.utils.get_query_params().name);
		frappe.route_options = null;
		if (opts.kind && !opts.act && !name) {
			ACTIONS.new();
			S.kind = opts.kind;
			page.set_title(K().page_title);
			render_all();
		}
		if (opts.act) open_act(opts.act);
		else if (name) open_invoice(name);
		else if (first) takeDraft();
		if (opts.list) my_docs(opts.kind === "act" ? "act" : "invoice");
	}
	wrapper.fop_apply = () => apply_options(false);

	call("defaults").then((d) => {
		S.defaults = d || {};
		S.currency = S.defaults.currency || "UAH";
		S.rows = [{ qty: 1, price: 0 }];
		root.find("#fop-inv-services").html((S.defaults.services || []).map((s) => `<option value="${esc(s.item_name)}">`).join(""));
		const org = S.defaults.organization;
		(org ? frappe.db.get_value("Organization", org, "title") : Promise.resolve({})).then((r) => {
			S.org_title = (r && r.message && r.message.title) || org || "";
			render_all();
			ready = true;
			apply_options(true);
		});
	});

	// ?draft=<key>: the draft of the AI assistant fills the form once; the invoice is created by the user
	function takeDraft() {
		const key = (frappe.route_options || {}).draft || frappe.utils.get_query_params().draft;
		if (!key) return;
		call("take_draft", { key: key }).then((draft) => {
			if (!draft || !draft.rows) return;
			fill({ counterparty: draft.counterparty, new_counterparty: draft.new_counterparty, currency: draft.currency || undefined, rows: draft.rows });
			frappe.show_alert({ message: draft.comment ? __("Чернетку заповнено: {0}", [draft.comment]) : __("Чернетку заповнено — перевірте і створіть рахунок"), indicator: "blue" });
		});
	}

	page.fop_invoice = { fill: fill, get_data: data };
};

frappe.pages["fop-invoice"].on_page_show = function (wrapper) {
	if (wrapper.fop_apply) wrapper.fop_apply();
};
