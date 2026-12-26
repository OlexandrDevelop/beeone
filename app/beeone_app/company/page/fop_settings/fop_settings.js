// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// «Налаштування» of the mode «ФОП»: cards instead of the accounting forms — my data, the single tax, the tax office and
// the КЕП, the accounts, the notifications and the mode. The look is the one of beeone_fop_desk.css (.fop-ui).
const FOP_SETTINGS = "beeone_app.company.page.fop_settings.fop_settings.";

frappe.pages["fop-settings"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "Налаштування", single_column: true });
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const icon = (name) => (window.beeone && beeone.ui ? beeone.ui.icon(name) : "");
	const group4 = (iban) => String(iban || "").replace(/\s+/g, "").replace(/(.{4})/g, "$1 ").trim();
	const root = $('<div class="fop-ui fop-set"></div>').appendTo($(page.body));
	const call = (method, args) => frappe.call({ method: FOP_SETTINGS + method, args: args || {}, freeze: true }).then((r) => r.message);
	let S = null;

	function card(key, ic, title, sub, body, action) {
		return `<section class="fop-card fop-set-card" data-card="${key}"><header class="fop-set-h"><span class="fop-set-ic">${icon(ic)}</span>
			<div><h3>${esc(title)}</h3><small>${sub}</small></div>${action || ""}</header>${body || ""}</section>`;
	}
	const row = (label, value, empty) => `<div class="fop-set-row"><span>${esc(label)}</span><b class="${value ? "" : "is-empty"}">${esc(value || empty || "не вказано")}</b></div>`;
	const edit = (key, label) => `<button class="fop-btn fop-btn--sm" data-edit="${key}">${icon("pencil")}<span>${label || "Змінити"}</span></button>`;

	function render() {
		const p = S.profile, t = S.tax, o = S.office, k = S.key;
		const key_text = k.verified ? `${esc(k.holder || "")}, діє до ${esc(frappe.datetime.str_to_user(k.valid_to))}` : k.has_key ? "збережено, але не перевірено" : "не завантажено";
		root.html(`
			${card("profile", "user", "Мої дані", "Для рахунків, актів і декларацій",
				row("ПІБ", p.proprietor_name) + row("РНОКПП", p.rnokpp) + row("Адреса", p.legal_address) + row("Телефон", p.phone) + row("Пошта", p.email),
				edit("profile"))}
			${card("tax", "percent", "Єдиний податок", t.since ? `з ${esc(frappe.datetime.str_to_user(t.since))}` : "",
				row("Група", t.group_label) + row("Ставка", t.rate ? `${t.rate} %` : t.group === "simplified_3" ? "5 %" : "за рішенням ради") + row("ПДВ", "неплатник"),
				edit("tax", "Змінити групу"))}
			${card("office", "landmark", "Податкова і підпис", "Щоб подавати декларацію з BeeOne",
				row("Податкова", o.code ? `${o.code} · ${o.name}` : "") + row("Ключ КЕП", key_text) +
				`<div class="fop-set-acts">${edit("office", o.code ? "Змінити податкову" : "Вказати податкову")}<button class="fop-btn fop-btn--sm" data-go="fop-reports">${icon("lock")}<span>${k.has_key ? "Ключ КЕП" : "Додати ключ КЕП"}</span></button></div>`)}
			${card("accounts", "wallet", "Рахунки", "Куди клієнти платять за рахунками",
				(S.accounts.length ? `<ul class="fop-set-accs">${S.accounts.map((a) => `<li><div><b>${esc(group4(a.iban))}</b><small>${esc(a.bank)} · ${esc(a.currency)}</small></div>
					${a.main ? '<span class="fop-chip is-good">основний</span>' : `<button class="fop-link" data-main="${esc(a.name)}">Зробити основним</button>`}</li>`).join("")}</ul>`
					: '<p class="fop-muted">Рахунків ще немає — додайте IBAN, щоб він був у рахунках клієнтам.</p>') +
				`<div class="fop-set-acts"><button class="fop-btn fop-btn--sm" data-edit="account">${icon("plus")}<span>Додати рахунок</span></button>
				<button class="fop-btn fop-btn--sm" data-go="fop-bank">${icon("link")}<span>Підключити банк</span></button></div>`)}
			${card("notify", "bell", "Нагадування", "Про податки й декларації — на пошту або в Telegram", "",
				`<button class="fop-btn fop-btn--sm" data-go="fop-notifications">${icon("chevron")}<span>Налаштувати</span></button>`)}
			${card("mode", "layout", "Режим", "Простий режим ФОП увімкнено",
				`<p class="fop-muted">Розширений режим відкриває повний облік: склад, зарплату, ПДВ і бухгалтерські документи. Усе введене зберігається, повернутися можна будь-коли.${S.simple_only ? " Він є в тарифах «Бізнес» і «Підприємство»." : ""}</p>`,
				S.simple_only ? '<button class="fop-btn fop-btn--sm" data-plan="1">Тарифи</button>' : S.demo_locked ? '<small class="fop-muted">У демо недоступно</small>' : '<button class="fop-btn fop-btn--sm" data-mode="0">Розширений режим</button>')}`);
		root.find("[data-edit]").on("click", function () { EDIT[this.dataset.edit](); });
		root.find("[data-go]").on("click", function () { frappe.set_route(this.dataset.go); });
		root.find("[data-main]").on("click", function () { call("set_main_account", { name: this.dataset.main }).then(load); });
		root.find("[data-plan]").on("click", () => frappe.set_route("Form", "BeeOne Account"));
		root.find("[data-mode]").on("click", () => frappe.confirm("Перейти в розширений режим? Меню покаже всі розділи обліку; повернутися можна так: «Налаштування» → «Параметри обліку» → «Облікова політика» → «Простий режим ФОП».", () =>
			frappe.call({ method: "beeone_app.company.fop_mode.set_mode", args: { simple: 0 }, freeze: true }).then(() => window.location.reload())));
	}

	const EDIT = {
		profile() {
			const p = S.profile;
			frappe.prompt([
				{ fieldname: "proprietor_name", fieldtype: "Data", label: "Прізвище, ім'я, по батькові", default: p.proprietor_name, reqd: 1 },
				{ fieldname: "rnokpp", fieldtype: "Data", label: "РНОКПП", default: p.rnokpp },
				{ fieldname: "legal_address", fieldtype: "Small Text", label: "Адреса", default: p.legal_address },
				{ fieldname: "phone", fieldtype: "Data", label: "Телефон", default: p.phone },
				{ fieldname: "email", fieldtype: "Data", options: "Email", label: "Пошта", default: p.email },
			], (v) => call("save_profile", { values: v }).then(done), "Мої дані", "Зберегти");
		},
		tax() {
			const t = S.tax;
			frappe.prompt([
				{ fieldname: "group", fieldtype: "Select", label: "Нова група", reqd: 1, default: t.group,
					options: Object.entries(t.groups).map(([value, label]) => ({ value, label })) },
				{ fieldname: "valid_from", fieldtype: "Date", label: "З дати (перше число місяця; порожньо — з наступного кварталу)" },
			], (v) => call("change_group", v).then((r) => { done(); frappe.show_alert({ message: `Група зміниться з ${frappe.datetime.str_to_user(r.valid_from)}`, indicator: "green" }); }),
			"Змінити групу єдиного податку", "Зберегти");
		},
		office() {
			const o = S.office;
			frappe.prompt([
				{ fieldname: "code", fieldtype: "Data", label: "Код податкової (4 цифри)", default: o.code, reqd: 1 },
				{ fieldname: "name", fieldtype: "Data", label: "Назва податкової", default: o.name, reqd: 1,
					description: "Як у Електронному кабінеті, напр. «ГУ ДПС у м. Києві»" },
			], (v) => call("save_office", v).then(done), "Ваша податкова", "Зберегти");
		},
		account() {
			frappe.prompt([
				{ fieldname: "iban", fieldtype: "Data", label: "IBAN", reqd: 1 },
				{ fieldname: "currency", fieldtype: "Select", label: "Валюта", options: ["UAH", "USD", "EUR"], default: "UAH" },
				{ fieldname: "main", fieldtype: "Check", label: "Основний рахунок" },
			], (v) => call("add_account", v).then(done), "Новий рахунок", "Додати");
		},
	};

	function done() {
		frappe.show_alert({ message: "Збережено", indicator: "green" });
		load();
	}

	function load() {
		call("get_settings").then((s) => { S = s; render(); });
	}
	load();
};
