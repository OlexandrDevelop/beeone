// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

const FOP_TAXES_METHOD = "beeone_app.tax_reporting.page.fop_taxes.fop_taxes.";

frappe.pages["fop-taxes"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "Податки", single_column: true });
	const esc = frappe.utils.escape_html;
	const icon = (name) => (window.beeone && beeone.ui ? beeone.ui.icon(name) : "");
	const this_year = new Date().getFullYear();
	const years = [];
	for (let y = this_year + 1; y >= this_year - 4; y--) years.push(String(y));
	const year_field = page.add_field({
		fieldname: "year",
		label: "Рік",
		fieldtype: "Select",
		options: years,
		default: String(this_year),
		change: () => load(),
	});
	const body = $(page.body);
	body.html(`
		<div class="fop-taxes-wrap fop-ui"><div class="fop-tx-kpis"></div><div class="fop-card fop-debt"></div><div class="fop-taxes">
			<div class="fop-taxes-left">
				<div class="fop-card fop-table-card"></div>
				<div class="fop-card fop-history"></div>
				<div class="fop-cabinet" id="fop-cabinet-state"></div>
			</div>
			<div class="fop-card fop-receipt"><div class="fop-empty">Оберіть суму в таблиці — відкриється квитанція</div></div>
		</div></div>`);
	const table_card = body.find(".fop-table-card");
	const history_card = body.find(".fop-history");
	const receipt_card = body.find(".fop-receipt");
	let current = null;

	const money = (value) => new Intl.NumberFormat("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value || 0);
	const plain = (value) => (value ? new Intl.NumberFormat("uk-UA", { maximumFractionDigits: 2 }).format(value) : "—");
	const parts = (value) => String(value).slice(0, 10).split("-");
	const date_short = (value) => (value ? `${parts(value)[2]}.${parts(value)[1]}` : "");
	const date_long = (value) =>
		new Date(value + "T00:00:00").toLocaleDateString("uk-UA", { day: "numeric", month: "long", year: "numeric" });
	const date_full = (value) => `${parts(value)[2]}.${parts(value)[1]}.${parts(value)[0]}`;
	const group4 = (iban) => String(iban).replace(/\s+/g, "").replace(/(.{4})/g, "$1 ").trim();
	const SHORT = { single_tax: "ЄП", military_levy: "ВЗ", ssc_self: "ЄСВ" };
	const short = (row) => (row.charge_kind === "ssc_self" ? SHORT.ssc_self : `${SHORT[row.charge_kind]} ${row.rate} %`);

	function year_value() {
		return year_field.get_value() || String(this_year);
	}

	function load(selected) {
		frappe.call({
			method: FOP_TAXES_METHOD + "get_taxes",
			args: { year: year_value() },
			callback: (r) => {
				current = r.message;
				render_kpis(current);
				render_table(current, selected);
				render_history(current);
				render_cabinet(current.cabinet);
			},
		});
	}

	function render_kpis(data) {
		const due = data.rows.filter((r) => r.due > 0).sort((a, b) => String(a.deadline).localeCompare(String(b.deadline)));
		const next = due[0];
		const left = next ? Math.round((new Date(String(next.deadline).slice(0, 10) + "T00:00:00") - new Date(frappe.datetime.get_today() + "T00:00:00")) / 864e5) : null;
		const when = left === null ? "" : left < 0 ? `прострочено на ${-left} дн.` : left === 0 ? "сьогодні" : `через ${left} дн.`;
		body.find(".fop-tx-kpis").html(`
			<div class="fop-card fop-tx-kpi ${due.length ? (left < 0 ? "is-bad" : "is-due") : "is-clear"}"><span>До сплати</span><b>${money(data.totals.due)} ₴</b>
				<small>${due.length ? `найближче: ${esc(short(next))} до ${date_long(next.deadline)} · ${when}` : "Усе сплачено — нових податків немає"}</small></div>
			<div class="fop-card fop-tx-kpi"><span>Сплачено за ${esc(String(data.year))}</span><b>${money(data.totals.paid)} ₴</b><small>нараховано ${money(data.totals.amount)} ₴</small></div>
			<div class="fop-card fop-tx-kpi fop-tx-year"><span>Рік</span><div class="fop-seg">${years.slice(1, 4).map((y) => `<button type="button" data-y="${y}" class="${y === year_value() ? "is-on" : ""}">${y}</button>`).join("")}</div></div>`);
		body.find(".fop-tx-kpis [data-y]").on("click", function () { year_field.set_value(this.dataset.y); });
	}

	function render_table(data, selected) {
		if (!data.rows.length) {
			table_card.html(`<div class="fop-empty">За ${esc(String(data.year))} рік ще немає нарахувань</div>`);
			receipt_card.html('<div class="fop-empty">Немає що сплачувати</div>');
			return;
		}
		let last_period = null;
		const rows = data.rows.map((row) => {
			const period = last_period === row.period_label ? "" : esc(row.period_label);
			last_period = row.period_label;
			return `<tr class="fop-row" data-kind="${row.charge_kind}" data-period="${row.tax_period}">
				<td>${period}</td>
				<td title="${esc(row.label)}">${esc(short(row))}</td>
				<td class="num">${plain(row.amount)}<span class="fop-hint" title="${esc(row.explain)}">ⓘ</span></td>
				<td class="num">${plain(row.paid)}</td>
				<td class="col-deadline">${date_short(row.deadline)}</td>
				<td class="col-state"><span class="fop-badge ${row.state}">${esc(row.state_label)}</span></td>
			</tr>`;
		});
		table_card.html(`<table class="fop-taxes-table fop-tx-main">
			<thead><tr><th class="col-period">Період</th><th class="col-tax">Податок</th><th class="num">Нараховано</th><th class="num">Сплачено</th>
			<th class="col-deadline">Строк</th><th class="col-state">Стан</th></tr></thead>
			<tbody>${rows.join("")}
			<tr class="fop-total"><td colspan="2">Разом ${esc(String(data.year))}</td><td class="num">${plain(data.totals.amount)}</td>
			<td class="num">${plain(data.totals.paid)}</td><td class="col-deadline"></td>
			<td class="col-state"><span class="fop-badge">залишок ${plain(data.totals.due)}</span></td></tr></tbody></table>`);
		table_card.find("tr.fop-row").on("click", function () {
			open_receipt($(this).data("kind"), $(this).data("period"));
		});
		const target = selected || first_due(data);
		if (target) open_receipt(target.charge_kind, target.tax_period);
	}

	function first_due(data) {
		const due = data.rows.filter((r) => r.due > 0);
		return due.length ? due[due.length - 1] : data.rows[0];
	}

	function render_history(data) {
		if (!data.history.length) {
			history_card.html('<h3 class="fop-tx-h">Історія сплат</h3><div class="fop-empty">У цьому році сплат ще не було</div>');
			return;
		}
		const rows = data.history.map(
			(h) => `<tr><td>${date_full(h.posting_date)}</td><td>${esc(h.label)}</td>
				<td>${esc(h.period_label)}</td><td class="num">${money(h.amount)}</td></tr>`
		);
		history_card.html(`<h3 class="fop-tx-h">Історія сплат</h3><table class="fop-taxes-table"><thead><tr><th>Дата</th><th>Податок</th>
			<th>Період</th><th class="num">Сума</th></tr></thead><tbody>${rows.join("")}</tbody></table>`);
	}

	function cabinet_amount(value) {
		if (value === null || value === undefined) return "—";
		return value < 0 ? `(${plain(-value)})` : plain(value);
	}

	function cabinet_head(data) {
		const title = data.as_of ? `Стан у кабінеті ДПС станом на ${date_full(data.as_of)}` : "Стан у кабінеті ДПС";
		return `<h3 class="fop-tx-h">${title}</h3>`;
	}

	function render_cabinet(data) {
		const box = body.find("#fop-cabinet-state");
		box.addClass("fop-card");
		if (data.key_missing) {
			box.html(`${cabinet_head(data)}<div class="fop-empty">Завантажте ключ КЕП на кроці 2
				<a href="/app/fop-reports">„Звітів“</a></div>`);
			return;
		}
		const at = data.at ? `Оновлено ${esc(String(data.at).slice(0, 16))}` : "Ще не оновлювалось";
		const error = data.error ? `<span class="fop-cabinet-error">${esc(data.error)}</span>` : "";
		const rows = data.rows.map((row) => {
			const hint = (row.hints || []).concat(row.note ? [row.note] : []).join(". ");
			const diff = row.diff === null ? "—" : cabinet_amount(row.diff);
			const penalty = [row.penalty, row.fine].some((v) => v) ? `${plain(row.penalty)} / ${plain(row.fine)}` : "—";
			const state = row.status === "match" ? "збігається" : row.status === "mismatch" ? "розбіжність" : "невідомий податок";
			return `<tr class="fop-cabinet-row ${row.status}">
				<td>${esc(row.tax_name || row.tax || row.budget_code)}</td>
				<td class="num">${cabinet_amount(row.cabinet)}</td>
				<td class="num">${row.ours === null ? "—" : cabinet_amount(row.ours)}</td>
				<td class="num">${diff}</td>
				<td class="num">${penalty}</td>
				<td class="col-state"><span class="fop-badge cabinet-${row.status}" title="${esc(hint)}">${state}</span></td>
			</tr>`;
		});
		const table = rows.length
			? `<table class="fop-taxes-table fop-cabinet-table"><thead><tr><th>Податок</th><th class="num">У кабінеті</th>
				<th class="num">У BeeOne</th><th class="num">Різниця</th><th class="num">Пеня / штраф</th><th class="col-state">Стан</th></tr></thead>
				<tbody>${rows.join("")}</tbody></table>`
			: '<div class="fop-empty">Знімок із кабінету ще не отримано</div>';
		box.html(`${cabinet_head(data)}<div class="fop-cabinet-bar"><button class="fop-btn fop-cabinet-refresh">Оновити з кабінету</button>
			<span class="fop-cabinet-at">${at}</span>${error}</div>${table}
			<div class="fop-cabinet-legend">Борг — число, переплата — у дужках</div>`);
		box.find(".fop-cabinet-refresh").on("click", () => {
			frappe.call({
				method: "beeone_app.tax_reporting.cabinet_balance.refresh",
				args: { organization: current.organization },
				freeze: true,
				callback: () => load(),
			});
		});
	}

	// «Перевірка заборгованості» by the register of BeeOne: free, no КЕП; the cabinet below adds the penalties of the ДПС
	let debt_year = null;
	function load_debt() {
		frappe.call({ method: FOP_TAXES_METHOD + "get_debt", callback: (r) => render_debt(r.message) });
	}

	function render_debt(data) {
		const box = body.find(".fop-debt");
		if (!data || !data.years.length) return box.hide();
		const year = data.years.find((y) => y.year === debt_year) || data.years.find((y) => y.debt > 0) || data.years[0];
		debt_year = year.year;
		const chip = (y) => `<button type="button" data-dy="${y.year}" class="fop-debt-year ${y.year === year.year ? "is-on" : ""}">${y.year}
			<span class="fop-chip is-${y.debt > 0 ? "bad" : y.overpaid > 0 ? "plan" : "good"}">${y.debt > 0 ? "−" + plain(y.debt) : y.overpaid > 0 ? "+" + plain(y.overpaid) : "✓"}</span></button>`;
		// T-3100: every cell has its caption (data-label): on a phone the table becomes one card per tax and the captions are read
		const cell = (label, value, cls) => `<td class="num ${cls || ""}${value === "—" ? " is-none" : ""}" data-label="${label}">${value}</td>`;
		const rows = year.taxes.map((t) => `<tr><td class="fop-debt-tax">${esc(t.label)}</td>${cell("Нараховано", plain(t.amount))}${cell("Сплачено", plain(t.paid))}
			${cell("Борг", t.debt > 0 ? plain(t.debt) + (t.overdue_since ? `<small>з ${date_full(t.overdue_since)}</small>` : "") : "—", t.debt > 0 ? "is-bad" : "")}
			${cell("До сплати", t.to_pay > 0 ? plain(t.to_pay) : "—")}${cell("Переплата", t.overpaid > 0 ? plain(t.overpaid) : "—")}</tr>`).join("");
		const verdict = data.debt > 0
			? `<div class="fop-debt-verdict is-bad">${icon("alert")}<div><b>Борг ${money(data.debt)} ₴</b><span>За нашими даними є прострочені податки. Сплатіть їх у таблиці нижче — щодня може нараховуватись пеня.</span></div></div>`
			: `<div class="fop-debt-verdict is-good">${icon("check")}<div><b>Боргів немає</b><span>За даними BeeOne усі строки дотримано${data.overpaid > 0 ? `, переплата ${money(data.overpaid)} ₴` : ""}.</span></div></div>`;
		box.show().html(`<header class="fop-card-h"><h3 class="fop-tx-h">Перевірка заборгованості</h3><span class="fop-muted">за даними BeeOne на ${date_full(data.on)}</span></header>
			${verdict}
			<div class="fop-debt-years">${data.years.map(chip).join("")}</div>
			${rows ? `<table class="fop-taxes-table fop-debt-table"><thead><tr><th>Податок</th><th class="num">Нараховано</th><th class="num">Сплачено</th><th class="num">Борг</th><th class="num">До сплати</th><th class="num">Переплата</th></tr></thead><tbody>${rows}</tbody></table>`
				: `<div class="fop-empty">За ${year.year} рік нарахувань немає</div>`}
			<p class="fop-debt-note">Пеню і нарахування самої ДПС показує Електронний кабінет — блок «Стан у кабінеті ДПС» нижче звіряє його з BeeOne (потрібен ключ КЕП).</p>`);
		box.find("[data-dy]").on("click", function () { debt_year = +this.dataset.dy; render_debt(data); });
	}

	function open_receipt(charge_kind, tax_period) {
		table_card.find("tr.fop-row").removeClass("active");
		table_card.find(`tr.fop-row[data-kind="${charge_kind}"][data-period="${tax_period}"]`).addClass("active");
		frappe.call({
			method: FOP_TAXES_METHOD + "get_receipt",
			args: { charge_kind, tax_period },
			callback: (r) => {
				if (r.message.need_requisites) return render_need_requisites(r.message, charge_kind, tax_period);
				render_receipt(r.message, charge_kind, tax_period);
			},
		});
	}

	function render_need_requisites(info, charge_kind, tax_period) {
		receipt_card.html(`<div class="fop-receipt-title">Квитанція · ${esc(info.tax_name)}</div>
			<div class="fop-explain">Щоб сформувати квитанцію, вкажіть рахунок казначейства для «${esc(info.title)}».
			Реквізити беруться в кабінеті ДПС або на сторінці «Реквізити для сплати» вашого ГУ ДПС.</div>
			<div class="fop-actions"><button class="fop-btn fop-btn--primary fop-requisites">Реквізити сплати</button></div>`);
		receipt_card.find(".fop-requisites").on("click", () => requisites_form(info, charge_kind, tax_period));
	}

	function requisites_form(info, charge_kind, tax_period) {
		frappe.prompt(
			[
				{ fieldname: "iban", fieldtype: "Data", label: "IBAN казначейства (UA..899998..)", reqd: 1 },
				{ fieldname: "recipient", fieldtype: "Data", label: "Одержувач (назва ГУ ДПС)", reqd: 1 },
				{ fieldname: "recipient_code", fieldtype: "Data", label: "ЄДРПОУ ГУ ДПС", reqd: 1 },
			],
			(values) => {
				frappe.call({
					method: FOP_TAXES_METHOD + "save_requisites",
					args: { charge_kind, ...values },
					freeze: true,
					callback: () => open_receipt(charge_kind, tax_period),
				});
			},
			`Реквізити сплати · ${info.title}`,
			"Зберегти"
		);
	}

	function render_receipt(data, charge_kind, tax_period) {
		const paid = data.due <= 0;
		receipt_card.html(`
			<div class="fop-receipt-title">Квитанція · ${esc(data.label)} за ${esc(data.period_label)}</div>
			<div class="fop-receipt-amount">${money(data.amount)} ₴</div>
			<div class="fop-receipt-sub">${paid ? "сплачено" : "до " + date_long(data.deadline)}</div>
			<div class="fop-receipt-body">
				<img class="fop-receipt-qr" alt="QR НБУ" src="${esc(data.qr_svg)}">
				<dl class="fop-receipt-fields">
					<dt>Отримувач</dt><dd>${esc(data.recipient)}</dd>
					<dt>Код</dt><dd>${esc(data.recipient_code)}</dd>
					<dt>IBAN</dt><dd>${esc(group4(data.iban))}</dd>
					<dt>Призначення</dt><dd>${esc(data.purpose)}</dd>
				</dl>
			</div>
			<div class="fop-explain">Як пораховано: ${esc(data.explain)}</div>
			<div class="fop-actions">
				<button class="fop-btn fop-btn--primary fop-copy">Копіювати реквізити</button>
				<button class="fop-btn fop-paid" ${paid ? "disabled" : ""}>Позначити сплаченим</button>
				${paid ? "" : '<button class="fop-btn fop-ics">Нагадати в календарі</button>'}
			</div>`);
		receipt_card.find(".fop-ics").on("click", () =>
			window.beeone_fop && beeone_fop.ics(`Сплатити ${data.label} за ${data.period_label} — ${money(data.amount)} грн`, data.deadline,
				`Отримувач: ${data.recipient}\nIBAN: ${data.iban}\nПризначення: ${data.purpose}`));
		receipt_card.find(".fop-copy").on("click", () => {
			const text = [
				`Отримувач: ${data.recipient}`,
				`Код: ${data.recipient_code}`,
				`IBAN: ${data.iban}`,
				`Сума: ${data.amount.toFixed(2)} грн`,
				`Призначення: ${data.purpose}`,
			].join("\n");
			frappe.utils.copy_to_clipboard(text);
		});
		receipt_card.find(".fop-paid").on("click", () => {
			frappe.confirm(`Позначити сплаченим ${money(data.amount)} грн? Буде проведено платіж із основного рахунку.`, () => {
				frappe.call({
					method: FOP_TAXES_METHOD + "mark_paid",
					args: { charge_kind, tax_period },
					freeze: true,
					callback: (r) => {
						frappe.show_alert({ message: `Платіж ${r.message.payment} проведено`, indicator: "green" });
						load({ charge_kind, tax_period });
					},
				});
			});
		});
	}

	load();
	load_debt();
};
