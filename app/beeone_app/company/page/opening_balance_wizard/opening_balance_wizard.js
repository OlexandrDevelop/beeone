// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Помічник введення початкових залишків» (T-2567, docs/компанія/помічник-введення-залишків.md): the steps «Початок →
// Параметри → Дані за розділами → Перевірка → Створення → Підсумок». The tables of the sections have the columns of the
// tables of «Введення початкових залишків»; the data come by hand, from a CSV file or from the clipboard and are kept in a
// draft of the browser until the documents are made. The server checks by the rules of the document and makes one
// document per section.
const OBW = "beeone_app.company.page.opening_balance_wizard.opening_balance_wizard";

frappe.pages["opening-balance-wizard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Помічник введення початкових залишків"), single_column: true });
	const $root = $(`<div class="obw" style="padding:12px 4px">
		<div class="obw-steps" style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:14px"></div>
		<div class="obw-body"></div>
		<div class="obw-nav" style="display:flex;gap:8px;margin-top:16px">
			<button class="btn btn-default btn-sm obw-back">${__("Назад")}</button>
			<button class="btn btn-primary btn-sm obw-next">${__("Далі")}</button>
		</div></div>`).appendTo(page.body);
	const DRAFT = `obw:${frappe.session.user}`;
	const state = { step: 0, layout: null, params: {}, data: {}, check: null, created: null, section: 0, groups: {} };

	const save_draft = () => localStorage.setItem(DRAFT, JSON.stringify({ params: state.params, data: state.data }));
	const sections = () => (state.layout.sections || []).filter((s) => (state.params.sections || []).includes(s.key));
	const esc = frappe.utils.escape_html;
	const money = (v) => format_currency(v || 0);

	function draw_steps() {
		$root.find(".obw-steps").html(
			state.layout.steps
				.map((s, i) => `<span class="indicator-pill ${i === state.step ? "blue" : i < state.step ? "green" : "gray"}">${i + 1}. ${esc(__(s.label))}</span>`)
				.join("")
		);
		$root.find(".obw-back").toggle(state.step > 0 && state.step < 5);
		$root.find(".obw-next").toggle(state.step < 5).text(state.step === 4 ? __("Створити документи") : __("Далі"));
	}

	function show() {
		draw_steps();
		const $body = $root.find(".obw-body").empty();
		[step_start, step_params, step_data, step_check, step_create, step_summary][state.step]($body);
	}

	function step_start($body) {
		$body.html(`<p>${__("Помічник створює документи «Введення початкових залишків» — по одному на кожен розділ: запаси, гроші, розрахунки з покупцями і постачальниками, підзвітні особи, персонал, майно.")}</p>
			<p class="text-warning">${__("Залишки вводяться один раз, на день перед початком обліку. Після закриття першого місяця змінити їх можна лише з дотриманням дати заборони редагування.")}</p>`);
	}

	function step_params($body) {
		const fg = new frappe.ui.FieldGroup({
			parent: $body,
			fields: [
				{ fieldname: "organization", label: __("Організація"), fieldtype: "Link", options: "Organization", reqd: 1, hidden: !state.layout.multiple_organizations },
				{ fieldname: "balance_date", label: __("Дата залишків"), fieldtype: "Date", reqd: 1 },
				{ fieldname: "warehouse", label: __("Склад"), fieldtype: "Link", options: "Business Unit", get_query: () => ({ filters: { unit_type: ["in", ["warehouse", "retail_store"]], deletion_mark: 0 } }) },
				{ fieldname: "post_documents", label: __("Проводити документи"), fieldtype: "Check" },
				{ fieldname: "sections", label: __("Розділи"), fieldtype: "MultiCheck", options: state.layout.sections.map((s) => ({ label: __(s.label), value: s.key, checked: (state.params.sections || []).includes(s.key) })) },
			],
		});
		fg.make();
		// the sections are checked by their options (MultiCheck takes no value)
		const { sections: _sections, ...values } = state.params;
		fg.set_values(values);
		state.read = () => {
			const values = fg.get_values(true) || {};
			values.sections = fg.get_field("sections").get_checked_options();
			const dropped = (state.params.sections || []).filter((s) => !values.sections.includes(s) && (state.data[s] || []).length);
			Object.assign(state.params, values);
			dropped.forEach((s) => delete state.data[s]);
		};
	}

	function section_group(section, $parent) {
		const meta = frappe.get_meta(section.child);
		const fields = section.columns
			.map((name) => meta && meta.fields.find((f) => f.fieldname === name))
			.filter(Boolean)
			.map((df) => ({ ...df, in_list_view: 1, read_only: 0 }));
		const fg = new frappe.ui.FieldGroup({
			parent: $parent,
			fields: [{ fieldname: "rows", label: __(section.label), fieldtype: "Table", cannot_add_rows: 0, in_place_edit: 1, data: state.data[section.key] || [], fields }],
		});
		fg.make();
		return fg;
	}

	function step_data($body) {
		const list = sections();
		if (!list.length) return $body.html(`<p>${__("Виберіть хоч один розділ")}</p>`);
		const section = list[Math.min(state.section, list.length - 1)];
		const $tabs = $(`<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px"></div>`).appendTo($body);
		list.forEach((s, i) =>
			$(`<button class="btn btn-xs ${s.key === section.key ? "btn-primary" : "btn-default"}">${esc(__(s.label))} (${(state.data[s.key] || []).length})</button>`)
				.on("click", () => {
					state.read && state.read();
					state.section = i;
					show();
				})
				.appendTo($tabs)
		);
		const $tools = $(`<div style="display:flex;gap:6px;margin-bottom:8px"></div>`).appendTo($body);
		const $table = $("<div></div>").appendTo($body);
		frappe.model.with_doctype(section.child, () => {
			const fg = section_group(section, $table);
			state.read = () => {
				state.data[section.key] = (fg.get_value("rows") || []).map(({ name, idx, doctype, __islocal, __checked, ...row }) => row);
				save_draft();
			};
			const put_rows = (rows) => {
				state.read();
				state.data[section.key] = (state.data[section.key] || []).concat(rows || []);
				save_draft();
				show();
			};
			const parse = (text) => frappe.xcall(`${OBW}.parse_rows`, { section: section.key, text }).then(put_rows);
			$(`<button class="btn btn-default btn-xs">${__("Шаблон CSV")}</button>`)
				.on("click", () =>
					frappe.xcall(`${OBW}.template`, { section: section.key }).then((head) => {
						const blob = new Blob(["﻿" + head + "\n"], { type: "text/csv" });
						const a = document.createElement("a");
						a.href = URL.createObjectURL(blob);
						a.download = `${section.key}.csv`;
						a.click();
					})
				)
				.appendTo($tools);
			$(`<button class="btn btn-default btn-xs">${__("Завантажити файл")}</button>`)
				.on("click", () => {
					const input = $('<input type="file" accept=".csv,.txt">').on("change", (e) => {
						const file = e.target.files[0];
						if (file) file.text().then(parse);
					});
					input.trigger("click");
				})
				.appendTo($tools);
			$(`<button class="btn btn-default btn-xs">${__("Вставити з буфера")}</button>`)
				.on("click", () => navigator.clipboard.readText().then(parse, () => frappe.msgprint(__("Немає доступу до буфера обміну"))))
				.appendTo($tools);
		});
	}

	function step_check($body) {
		$body.html(`<p class="text-muted">${__("Перевірка…")}</p>`);
		frappe.xcall(`${OBW}.check`, { params: state.params, data: state.data }).then((r) => {
			state.check = r;
			const rows = r.sections
				.map(
					(s) => `<tr><td>${esc(__(s.label))}</td><td class="text-right">${s.rows}</td><td class="text-right">${money(s.total)}</td>
					<td>${s.error ? `<span class="text-danger">${esc(s.error)}</span>` : s.rows ? `<span class="text-success">${__("Без помилок")}</span>` : `<span class="text-muted">${__("Немає рядків")}</span>`}
					${s.existing.length ? `<div class="text-warning small">${__("Уже є документи на цю дату")}: ${s.existing.map(esc).join(", ")}</div>` : ""}</td></tr>`
				)
				.join("");
			$body.html(`<table class="table table-bordered"><thead><tr><th>${__("Розділ")}</th><th class="text-right">${__("Рядків")}</th><th class="text-right">${__("Сума")}</th><th>${__("Перевірка")}</th></tr></thead><tbody>${rows}</tbody></table>${balance_html(r.balance)}`);
		});
	}

	function balance_html(b) {
		return `<table class="table table-bordered" style="max-width:520px"><tbody>
			<tr><td>${__("Активи (запаси, гроші, борги покупців, видані аванси, підзвітні, майно)")}</td><td class="text-right">${money(b.assets)}</td></tr>
			<tr><td>${__("Зобов'язання (борги постачальникам, отримані аванси, зарплата)")}</td><td class="text-right">${money(b.liabilities)}</td></tr>
			<tr><td><b>${__("Різниця — власний капітал (рахунок введення залишків)")}</b></td><td class="text-right"><b>${money(b.difference)}</b></td></tr>
			</tbody></table>`;
	}

	function step_create($body) {
		const errors = (state.check && state.check.sections.filter((s) => s.error)) || [];
		$body.html(`<p>${__("Буде створено по одному документу на розділ з рядками")}${state.params.post_documents ? __(" і проведено") : ""}.</p>
			${errors.length ? `<p class="text-danger">${__("Розділи з помилками не створяться, доки їх не виправлено")}: ${errors.map((s) => esc(__(s.label))).join(", ")}</p>` : ""}`);
	}

	function step_summary($body) {
		const r = state.created || { documents: [], balance: { assets: 0, liabilities: 0, difference: 0 } };
		const rows = r.documents
			.map(
				(d) => `<tr><td>${esc(__(d.label))}</td><td>${d.name ? `<a href="${frappe.utils.get_form_link("Opening Balance Entry", d.name)}">${esc(d.name)}</a>` : "—"}</td>
				<td>${esc(d.status)}${d.error ? `<div class="text-danger small">${esc(d.error)}</div>` : ""}</td></tr>`
			)
			.join("");
		$body.html(`<table class="table table-bordered"><thead><tr><th>${__("Розділ")}</th><th>${__("Документ")}</th><th>${__("Стан")}</th></tr></thead><tbody>${rows}</tbody></table>${balance_html(r.balance)}
			<button class="btn btn-default btn-sm obw-stock">${__("Звіт про залишки запасів")}</button>
			<button class="btn btn-default btn-sm obw-cash">${__("Звіт про грошові кошти")}</button>
			<button class="btn btn-default btn-sm obw-again">${__("Почати знову")}</button>`);
		$body.find(".obw-stock").on("click", () => frappe.set_route("query-report", "Stock Balance Report"));
		$body.find(".obw-cash").on("click", () => frappe.set_route("query-report", "Cash Balance Report"));
		$body.find(".obw-again").on("click", () => {
			localStorage.removeItem(DRAFT);
			state.data = {};
			state.step = 1;
			show();
		});
	}

	$root.find(".obw-back").on("click", () => {
		state.read && state.read();
		state.read = null;
		state.step -= 1;
		show();
	});
	$root.find(".obw-next").on("click", () => {
		state.read && state.read();
		state.read = null;
		save_draft();
		if (state.step === 4) {
			return frappe
				.call({ method: `${OBW}.create`, args: { params: state.params, data: state.data }, freeze: true, freeze_message: __("Створення документів…") })
				.then((r) => {
					state.created = r.message;
					if ((r.message.documents || []).every((d) => !d.error)) localStorage.removeItem(DRAFT);
					state.step = 5;
					show();
				});
		}
		if (state.step === 1 && !(state.params.sections || []).length) return frappe.msgprint(__("Виберіть хоч один розділ"));
		state.step += 1;
		show();
	});

	frappe.xcall(`${OBW}.get_layout`).then((layout) => {
		state.layout = layout;
		const draft = JSON.parse(localStorage.getItem(DRAFT) || "null");
		state.params = Object.assign({}, layout.defaults, draft ? draft.params : {});
		state.data = draft ? draft.data || {} : {};
		show();
	});
};
