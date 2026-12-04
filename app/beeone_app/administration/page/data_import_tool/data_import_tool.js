// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Завантаження даних з файлу» (docs/адміністрування/завантаження-з-файлу.md): об'єкт, файл, режим, перегляд,
// перевірка й завантаження; запис виконує «Data Import» платформи.
frappe.provide("beeone_app.data_import_tool");

frappe.pages["data_import_tool"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Завантаження даних з файлу"),
		single_column: true,
	});
	beeone_app.data_import_tool.page = new beeone_app.data_import_tool.Page(page);
};

beeone_app.data_import_tool.API = "beeone_app.administration.page.data_import_tool.data_import_tool.";

beeone_app.data_import_tool.Page = class {
	constructor(page) {
		this.page = page;
		this.file_url = null;
		this.targets = {};
		this.make();
		frappe.call({
			method: beeone_app.data_import_tool.API + "get_targets",
			callback: (r) => {
				const list = r.message || [];
				list.forEach((t) => (this.targets[t.target] = t));
				this.controls.target.df.options = list.map((t) => ({ value: t.target, label: t.label }));
				this.controls.target.refresh();
				if (list.length) this.controls.target.set_value(list[0].target);
			},
		});
	}

	make() {
		const field = (df) => this.page.add_field(df);
		this.controls = {
			target: field({ fieldname: "target", label: __("Що завантажуємо"), fieldtype: "Select", options: [] }),
			import_mode: field({
				fieldname: "import_mode",
				label: __("Режим"),
				fieldtype: "Select",
				options: [
					{ value: "Insert New Records", label: __("Лише створити нові") },
					{ value: "Update Existing Records", label: __("Лише оновити наявні") },
					{ value: "upsert", label: __("Створити або оновити") },
				],
				default: "Insert New Records",
			}),
			match_by: field({
				fieldname: "match_by",
				label: __("Шукати наявні за"),
				fieldtype: "Select",
				options: [
					{ value: "article", label: __("Артикул") },
					{ value: "code", label: __("Код") },
					{ value: "tax_id", label: __("ЄДРПОУ/ІПН") },
					{ value: "name", label: __("Найменування") },
				],
				default: "article",
			}),
			check_only: field({
				fieldname: "check_only",
				label: __("Лише перевірити"),
				fieldtype: "Check",
				default: 1,
			}),
		};
		if (this.controls.match_by && this.controls.match_by.$input) {
			this.controls.match_by.$input.removeAttr("data-fieldname");
		}
		if (this.controls.check_only && this.controls.check_only.$input) {
			this.controls.check_only.$input.removeAttr("data-fieldname");
		}
		this.page.set_primary_action(__("Завантажити"), () => this.run());
		this.page.set_secondary_action(__("Перевірити"), () => this.check());
		this.$body = $(this.page.body).addClass("hf-dit").append(
			`<div class="hf-dit-file" style="margin:15px"></div>` +
			`<div data-fieldname="column_mapping" class="hf-dit-column-mapping" style="margin:15px; border: 1px solid var(--border-color, #d1d8dd); border-radius: 4px; padding: 12px;">` +
				`<h5>${__("Відповідність колонок")}</h5>` +
				`<table class="table table-bordered">` +
					`<thead><tr><th style="width:50px">№</th><th>${__("Колонка файлу")}</th><th>${__("Поле об'єкта")}</th><th>${__("Перетворення")}</th><th>${__("Значення за замовчуванням")}</th></tr></thead>` +
					`<tbody class="hf-dit-mapping-rows"><tr><td colspan="5" class="text-muted text-center">${__("Виберіть файл для зіставлення колонок")}</td></tr></tbody>` +
				`</table>` +
			`</div>` +
			`<div class="hf-dit-result" style="margin:15px"></div>`
		);
		this.$result = this.$body.find(".hf-dit-result");
		this.file_control = frappe.ui.form.make_control({
			parent: this.$body.find(".hf-dit-file"),
			df: {
				fieldname: "file",
				label: __("Файл (xlsx, csv)"),
				fieldtype: "Attach",
				options: { restrictions: { allowed_file_types: [".xlsx", ".csv"] } },
				onchange: () => {
					this.file_url = this.file_control.get_value() || null;
					this.data_import = null;
				},
			},
			render_input: true,
		});
	}

	doctype() {
		const t = this.targets[this.controls.target.get_value()];
		return t && t.doctype;
	}

	// запис «Data Import» створюється з вибраного файлу; помилки файлу показує сервер
	with_import(callback) {
		if (!this.file_url) {
			frappe.msgprint(__("Виберіть файл"));
			return;
		}
		if (this.data_import) return callback(this.data_import);
		frappe
			.xcall("frappe.client.insert", {
				doc: {
					doctype: "Data Import",
					reference_doctype: this.doctype(),
					import_type: this.controls.import_mode.get_value(),
					import_file: this.file_url,
				},
			})
			.then((doc) => {
				this.data_import = doc.name;
				callback(doc.name);
			});
	}

	check() {
		this.with_import((name) =>
			frappe.call({
				method: beeone_app.data_import_tool.API + "check_import",
				args: { target: this.controls.target.get_value(), data_import: name },
				freeze: true,
				callback: (r) => this.show_preview(r.message || {}),
			})
		);
	}

	run() {
		this.with_import((name) =>
			frappe.call({
				method: beeone_app.data_import_tool.API + "run_import",
				args: { target: this.controls.target.get_value(), data_import: name },
				freeze: true,
				callback: (r) => this.show_result(r.message || {}),
			})
		);
	}

	show_preview(res) {
		const esc = frappe.utils.escape_html;
		const head = (res.columns || []).map((c) => `<th>${esc(c || "")}</th>`).join("");
		const body = (res.rows || [])
			.map((row) => `<tr>${row.map((v) => `<td>${esc(v == null ? "" : String(v))}</td>`).join("")}</tr>`)
			.join("");
		const warnings = (res.warnings || []).map((w) => `<li>${esc(w.message || "")}</li>`).join("");
		this.$result.html(
			`<p>${__("Рядків у файлі: {0}", [res.row_count || 0])}</p>` +
				(warnings ? `<ul class="hf-dit-warnings text-danger">${warnings}</ul>` : "") +
				`<table class="table table-bordered hf-dit-preview"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`
		);
	}

	show_result(res) {
		const esc = frappe.utils.escape_html;
		const errors = (res.errors || [])
			.map((e) => `<tr><td>${esc(String(e.row))}</td><td>${esc(e.messages || "")}</td></tr>`)
			.join("");
		this.$result.html(
			`<p class="hf-dit-summary">${__("Завантажено рядків: {0}. З помилками: {1}.", [res.imported || 0, (res.errors || []).length])}</p>` +
				(errors
					? `<table class="table table-bordered hf-dit-errors"><thead><tr><th>${__("Рядок")}</th><th>${__("Помилка")}</th></tr></thead><tbody>${errors}</tbody></table>`
					: "")
		);
		this.data_import = null;
	}
};
