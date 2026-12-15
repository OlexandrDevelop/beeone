// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// The page «Підключити банк» (mode «ФОП»): the banks as cards, then the token with a short instruction where to take it.
// The look is the one of beeone_fop_desk.css (.fop-ui); the work is done by beeone_app.money.fop_bank.
const FOP_BANK_METHOD = "beeone_app.money.page.fop_bank.fop_bank.";

frappe.pages["fop-bank"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "Підключити банк", single_column: true });
	const body = $(page.body);
	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const icon = (name) => (window.beeone && beeone.ui ? beeone.ui.icon(name) : "");
	const INFO = {
		monobank: { mark: "mono", hint: "Миттєво, через особистий токен", steps: ["Відкрийте api.monobank.ua з телефона, де встановлено monobank", "Підтвердіть вхід у застосунку й скопіюйте токен", "Вставте токен нижче — виписка за 90 днів підтягнеться сама"] },
		privat: { mark: "П", hint: "Автоклієнт Приват24 для бізнесу", steps: ["Приват24 для бізнесу → Каталог послуг → «Інтеграція (Автоклієнт)»", "Додайте застосунок «BeeOne» і скопіюйте ID та токен", "Вставте їх нижче — виписка за 90 днів підтягнеться сама"] },
		file: { mark: "", hint: "ПУМБ, Ощадбанк, Райффайзен та інші — виписка файлом (iBank2, Excel, CSV)", steps: [] },
	};
	const root = $('<div class="fop-ui fop-bank"></div>').appendTo(body);

	function show_banks(banks) {
		page.clear_primary_action();
		root.html(`<div class="fop-bank-hero">${icon("landmark")}<div><h2>Підключіть банк — і забудьте про ручне введення</h2>
			<p>Кожне надходження саме потрапить у книгу доходів. BeeOne використовує доступ лише для читання виписки.</p></div></div>
			<div class="fop-bank-cards">${banks.map((b, i) => {
				const info = INFO[b.value] || { hint: "" };
				return `<button type="button" class="fop-card fop-bank-card is-${esc(b.value)}" data-i="${i}">
					<span class="fop-bank-logo">${info.mark ? esc(info.mark) : icon("file")}</span>
					<b>${esc(b.label)}</b><small>${esc(info.hint)}</small><span class="fop-link">Підключити ${icon("chevron")}</span></button>`;
			}).join("")}</div>`);
		root.find("[data-i]").on("click", function () { choose(banks[+this.dataset.i], banks); });
	}

	function choose(bank, banks) {
		frappe.call({
			method: FOP_BANK_METHOD + "choose_bank",
			args: { bank: bank.value },
			callback: (r) => {
				if (r.message.page) return frappe.set_route(r.message.page);
				show_token_form(bank, r.message, banks);
			},
		});
	}

	function show_token_form(bank, step, banks) {
		const info = INFO[bank.value] || { steps: [] };
		root.html(`<button class="fop-link fop-bank-back" type="button">← Інший банк</button>
			<div class="fop-card fop-bank-form">
				<div class="fop-bank-form-h"><span class="fop-bank-logo is-${esc(bank.value)}">${esc(info.mark || "")}</span><div><h3>${esc(bank.label)}</h3><small>${esc(info.hint || "")}</small></div></div>
				${info.steps.length ? `<ol class="fop-bank-steps">${info.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>` : ""}
				<div class="fop-bank-fields"></div>
				<button class="fop-btn fop-btn--primary fop-btn--lg fop-btn--block" data-act="connect">${icon("link")}<span>Підключити</span></button>
				<p class="fop-muted fop-bank-safe">${icon("lock")} Токен зберігається зашифрованим; BeeOne лише читає виписку.</p>
			</div>`);
		const fields = [];
		if (step.needs_client_id) fields.push({ fieldname: "client_id", fieldtype: "Data", label: "ID", reqd: 1 });
		fields.push({ fieldname: "token", fieldtype: "Password", label: "Токен", reqd: 1 });
		fields.push({ fieldname: "iban", fieldtype: "Data", label: "IBAN (якщо рахунку ще немає)" });
		const group = new frappe.ui.FieldGroup({ fields, body: root.find(".fop-bank-fields")[0] });
		group.make();
		root.find(".fop-bank-back").on("click", () => show_banks(banks));
		root.find('[data-act="connect"]').on("click", () => {
			const values = group.get_values();
			if (!values) return;
			frappe.call({
				method: FOP_BANK_METHOD + "connect",
				args: { bank: bank.value, ...values },
				freeze: true,
				callback: () => {
					frappe.show_alert({ message: "Банк підключено. Виписка за 90 днів завантажується у фоні", indicator: "green" });
					show_banks(banks);
				},
			});
		});
	}

	frappe.call({ method: FOP_BANK_METHOD + "get_layout", callback: (r) => show_banks(r.message.banks) });
};
