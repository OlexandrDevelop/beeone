// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

const FOP_REPORTS_METHOD = "beeone_app.tax_reporting.page.fop_reports.fop_reports.";

frappe.pages["fop-reports"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "Звіти", single_column: true });
	const body = $(page.body);
	const call = (method, args, callback) =>
		frappe.call({ method: FOP_REPORTS_METHOD + method, args, freeze: true, callback: (r) => callback(r.message) });
	const money = (value) => `${new Intl.NumberFormat("uk-UA", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value || 0)} ₴`;
	let current = { organization: null, year: new Date().getFullYear() };
	const CHECKS = {
		"REQ-1": "Вкажіть РНОКПП у картці організації",
		"REQ-2": "Вкажіть код і назву вашої ДПС — поля в кроці 2",
		"REQ-3": "Вкажіть підписанта в «Налаштуваннях звітності»",
	};
	const ROMAN = ["", "I", "II", "III", "IV"];
	const MONTHS = ["січень", "лютий", "березень", "квітень", "травень", "червень", "липень", "серпень", "вересень", "жовтень", "листопад", "грудень"];

	// "2026/1" -> "I кв. 2026"; the year and the month are written out, a long name of a declaration is cut to one line
	function period_text(row) {
		const n = row.period_number;
		if (row.periodicity === "quarter" && ROMAN[n]) return `${ROMAN[n]} кв. ${row.year}`;
		if (row.periodicity === "half_year") return `I пів. ${row.year}`;
		if (row.periodicity === "nine_months") return `9 міс. ${row.year}`;
		if (row.periodicity === "month" && MONTHS[n - 1]) return `${MONTHS[n - 1]} ${row.year}`;
		if (row.periodicity === "year") return `${row.year} рік`;
		return row.period_label;
	}
	const short_name = (row) => (row.wizard ? "Декларація ЄП" : row.item);

	const esc = (v) => frappe.utils.escape_html(v == null ? "" : String(v));
	const icon = (name) => (window.beeone && beeone.ui ? beeone.ui.icon(name) : "");
	const TONE = { accepted: "good", sent: "plan", signed: "plan", ready: "warn", rejected: "bad", early: "none" };
	const MON = ["січ", "лют", "бер", "кві", "тра", "чер", "лип", "сер", "вер", "жов", "лис", "гру"];
	const root = $('<div class="fop-ui fop-rep"></div>');

	function show_list() {
		page.clear_primary_action();
		body.empty().append(root.empty());
		call("get_reports", { organization: current.organization, year: current.year }, (data) => {
			current.organization = data.organization;
			page.set_title(`Звіти ${data.year}`);
			const today = frappe.datetime.get_today();
			const next = data.rows.find((r) => !["accepted", "sent", "signed"].includes(r.state) && String(r.deadline) >= today);
			const done = data.rows.filter((r) => r.state === "accepted").length;
			root.html(`
				<div class="fop-rep-top">
					<div class="fop-card fop-rep-kpi ${next ? "is-due" : "is-clear"}"><span>${next ? "Наступна декларація" : "Звітність"}</span>
						<b>${next ? esc(short_name(next) + " · " + period_text(next)) : "Усе подано"}</b>
						<small>${next ? `подати до ${esc(frappe.datetime.str_to_user(next.deadline))} · ${esc(in_days(next.deadline, today))}` : "Нових звітів найближчим часом немає"}</small>
						${next ? '<button class="fop-link fop-rep-ics">' + icon("calendar") + " Нагадати в календарі</button>" : ""}</div>
					<div class="fop-card fop-rep-kpi"><span>Прийнято за ${esc(String(data.year))}</span><b>${done} з ${data.rows.length}</b>
						<div class="fop-rep-progress"><i style="width:${data.rows.length ? (done / data.rows.length) * 100 : 0}%"></i></div></div>
					<div class="fop-card fop-rep-kpi fop-rep-year"><span>Рік</span><div class="fop-seg">${[0, 1, 2].map((k) => {
						const y = new Date().getFullYear() - k;
						return `<button type="button" data-y="${y}" class="${y === +data.year ? "is-on" : ""}">${y}</button>`;
					}).join("")}</div></div>
				</div>
				<div class="fop-rep-list">${data.rows.map((row, i) => item(row, i)).join("") || '<div class="fop-card fop-muted">За цей рік звітів немає</div>'}</div>`);
			// T-3100: «Подати» from the home screen (route option open) goes straight into the declaration: 1 tap from the home
			const opts = frappe.route_options || {};
			if (opts.open) {
				frappe.route_options = null;
				const target = data.rows.find((r) => r.wizard && ["ready", "rejected", "signed", "not_created"].includes(r.state) && String(r.deadline) >= today) || next;
				if (target && target.wizard && target.state !== "early") return open_report(target);
			}
			root.find(".fop-rep-ics").on("click", () => window.beeone_fop && beeone_fop.ics(`Подати ${short_name(next)} · ${period_text(next)}`, next.deadline, "BeeOne → Звіти → Заповнити і подати"));
			root.find("[data-y]").on("click", function () { current.year = +this.dataset.y; show_list(); });
			root.find("[data-open]").on("click", function () { open_report(data.rows[+this.dataset.open]); });
			root.find("[data-filed]").on("click", function () {
				const row = data.rows[+this.dataset.filed];
				frappe.prompt([{ fieldname: "reg_number", fieldtype: "Data", label: "Реєстраційний номер квитанції ДПС (необов'язково)" }], (v) =>
					call("mark_filed", { organization: current.organization, year: row.year, period: row.periodicity === "quarter" ? row.period_number : 4, reg_number: v.reg_number }, () => {
						frappe.show_alert({ message: `${short_name(row)} · ${period_text(row)}: позначено поданою`, indicator: "green" });
						show_list();
					}), `${short_name(row)} · ${period_text(row)} — вже подано?`, "Так, подано");
			});
			root.find("[data-doc]").on("click", function () { frappe.set_route("Form", "Regulated Report", data.rows[+this.dataset.doc].report); });
		});
	}

	function in_days(deadline, today) {
		const n = Math.round((new Date(String(deadline).slice(0, 10) + "T00:00:00") - new Date(today + "T00:00:00")) / 864e5);
		return n < 0 ? `минуло ${-n} дн.` : n === 0 ? "сьогодні" : n === 1 ? "завтра" : `через ${n} дн.`;
	}

	function item(row, i) {
		const d = new Date(String(row.deadline).slice(0, 10) + "T00:00:00");
		const tone = TONE[row.state] || "plan";
		const action = row.wizard && row.state !== "early"
			? `<button class="fop-btn ${row.state === "accepted" ? "" : "fop-btn--primary"}" data-open="${i}">${row.state === "accepted" ? "Переглянути" : "Заповнити і подати"}</button>`
			: row.report ? `<button class="fop-btn" data-doc="${i}">Документ</button>` : "";
		const outside = row.wizard && ["ready", "rejected", "signed"].includes(row.state)
			? `<button class="fop-link fop-rep-outside" data-filed="${i}" title="Подали в Електронному кабінеті, M.E.Doc чи іншій програмі">Вже подано</button>` : "";
		return `<div class="fop-card fop-rep-item tone-${tone}" title="${esc(row.item + " за " + row.period_label)}">
			<div class="fop-cal"><span>${MON[d.getMonth()]}</span><b>${d.getDate()}</b></div>
			<div class="fop-rep-main"><b>${esc(short_name(row))} · ${esc(period_text(row))}</b><small>подати до ${esc(frappe.datetime.str_to_user(row.deadline))}</small></div>
			<span class="fop-chip is-${tone}">${row.state === "accepted" ? icon("check") : ""}${esc(row.state_label)}</span>
			${outside}${action}</div>`;
	}

	function open_report(row) {
		const quarter = row.periodicity === "quarter" ? row.period_number : 4;
		call("open_report", { organization: current.organization, year: row.year, period: quarter }, (data) =>
			show_steps(row, data)
		);
	}

	function show_steps(row, data) {
		body.empty();
		page.set_primary_action("До списку", show_list);
		const steps = $('<div class="fop-ui fop-reports-steps"></div>').appendTo(body);
		$(`<div class="fop-rep-head"><small>Декларація платника єдиного податку</small><b>${esc(period_text(row))}</b></div>`).appendTo(steps);
		const numbers = data.numbers;
		const first = $('<div class="fop-card fop-reports-step"><h4><i>1</i>Перевірте цифри</h4></div>').appendTo(steps);
		numbers.lines.forEach((line) => {
			$('<div class="fop-reports-line"></div>')
				.append($("<span></span>").text(line.title), $("<b></b>").text(money(line.amount)))
				.appendTo(first);
			$('<div class="fop-reports-how"></div>').text(line.how).appendTo(first);
		});
		if (numbers.checks.length) {
			const warn = $(`<div class="fop-rep-warn">${icon("alert")}<div><b>Перед підписанням</b><ul></ul></div></div>`).appendTo(first);
			[...new Set(numbers.checks.map((c) => CHECKS[c.code] || c.text))].forEach((t) => $("<li></li>").text(t).appendTo(warn.find("ul")));
		}
		$('<button class="fop-btn"></button>').text("Завантажити XML").appendTo(first).on("click", () =>
			window.open(`/api/method/beeone_app.tax_reporting.xml_export.download_xml?name=${encodeURIComponent(data.report)}`)
		);
		const second = $('<div class="fop-card fop-reports-step"><h4><i>2</i>Підпишіть ключем КЕП</h4></div>').appendTo(steps);
		render_key(second, data.key, data.report, row);
		const third = $('<div class="fop-card fop-reports-step"><h4><i>3</i>Надішліть у ДПС</h4></div>').appendTo(steps);
		render_send(third, data.report);
	}

	function render_key(box, key, report, row) {
		box.find(".fop-reports-key").remove();
		const area = $('<div class="fop-reports-key"></div>').appendTo(box);
		if (key.verified) {
			area.text(`Ключ перевірено: ${key.holder || ""}, діє до ${key.valid_to || ""}`);
			return;
		}
		$("<p></p>").text(key.message).appendTo(area);
		const fields = [
			{ fieldname: "key_file", fieldtype: "Attach", label: "Файл ключа (Key-6.dat, .jks, .pfx)", reqd: 1 },
			{ fieldname: "password", fieldtype: "Password", label: "Пароль до ключа", reqd: 1 },
		];
		if (key.needs_office_code) {
			fields.push({ fieldname: "office", fieldtype: "Data", label: "Код ДПС (4 цифри)", reqd: 1 });
			fields.push({ fieldname: "office_name", fieldtype: "Data", label: "Назва ДПС", reqd: 1 });
		}
		const group = new frappe.ui.FieldGroup({ fields, body: area[0] });
		group.make();
		$('<button class="fop-btn fop-btn--primary"></button>').text("Зберегти і перевірити ключ").appendTo(area).on("click", () => {
			const values = group.get_values();
			if (!values) return;
			const input = area.find("input[type=file]")[0];
			const file = input && input.files[0];
			if (!file) return frappe.msgprint("Оберіть файл ключа");
			const reader = new FileReader();
			reader.onload = () => {
				const content = reader.result.split(",")[1];
				call("save_key", { organization: current.organization, file_name: file.name, content, password: values.password,
					tax_office_code: values.office, tax_office_name: values.office_name }, (r) => {
					frappe.show_alert({ message: r.message, indicator: r.ok ? "green" : "red" });
					call("get_key_status", { organization: current.organization }, (k) => render_key(box, k, report, row));
				});
			};
			reader.readAsDataURL(file);
		});
	}

	function render_send(box, report) {
		const out = $("<p></p>").appendTo(box);
		$('<button class="fop-btn fop-btn--primary"></button>').text("Підписати і надіслати").appendTo(box).on("click", () =>
			call("send", { report }, (r) => out.text(r.status))
		);
		$('<button class="fop-btn"></button>').text("Оновити квитанції").appendTo(box)
			.on("click", () => call("refresh", { report }, (r) => out.text(r.reason ? `${r.status}: ${r.reason}` : r.status)));
	}

	page.set_secondary_action("Оновити", show_list);
	show_list();
	// the page stays loaded: the next visit with the route option open shows the declaration again
	wrapper.fop_fresh = true;
	wrapper.fop_apply = () => {
		if (wrapper.fop_fresh) { wrapper.fop_fresh = false; return; }
		if ((frappe.route_options || {}).open) show_list();
	};
};
frappe.pages["fop-reports"].on_page_show = function (wrapper) { if (wrapper.fop_apply) wrapper.fop_apply(); };
