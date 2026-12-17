// «Обробка табличної частини» (T-2936, like 1С): the button over every table of goods or services of every document
// opens a window with a COPY of the rows (a check mark on each); the action (change the prices by %, a price type,
// distribute a sum, round, VAT, discount, unit of the places, delete checked, order, add from a document) works on
// the copy; the form gets the rows only by «ОК». The sums and VAT are counted by the server with the «При зміні»
// handlers of the form (core/table_processing.py), not here. docs/платформа-обробка-табличної-частини.md.

frappe.provide("beeone_app.table_processing");

beeone_app.table_processing.API = "beeone_app.core.table_processing";
beeone_app.table_processing.LABEL = "Обробка табличної частини";
beeone_app.table_processing.ROUND_STEPS = ["0.01", "0.05", "0.1", "0.5", "1", "5", "10", "50", "100"];
beeone_app.table_processing.ACTIONS = [
	["add_from_document", "Додати з документа"],
	["change_percent", "Змінити ціни на %"],
	["price_type", "Встановити ціни за типом"],
	["distribute_amount", "Розподілити суму по сумах"],
	["distribute_qty", "Розподілити суму по кількості"],
	["round_price", "Округлити ціни до"],
	["vat_rate", "Встановити ставку ПДВ"],
	["discount", "Встановити знижку"],
	["fill_places_uom", "Заповнити одиницю виміру місць"],
	["delete_checked", "Видалити відмічені рядки"],
	["order_rows", "Упорядкувати рядки"],
];
// the parameter of an action: [fieldname, fieldtype, options]
beeone_app.table_processing.PARAMS = {
	add_from_document: [["source_doctype", "Select", "@sources"], ["source_name", "Link", "@source"]],
	change_percent: [["percent", "Float", ""]],
	price_type: [["price_type", "Link", "Price Type"]],
	distribute_amount: [["amount", "Currency", ""]],
	distribute_qty: [["amount", "Currency", ""]],
	round_price: [["step", "Select", "@steps"]],
	vat_rate: [["vat_rate", "Link", "VAT Rate"]],
	discount: [["percent", "Float", ""]],
	fill_places_uom: [["uom", "Link", "UOM"]],
	delete_checked: [],
	order_rows: [["key", "Select", "@keys"], ["descending", "Check", ""]],
};
beeone_app.table_processing.ORDER_LABELS = { item_name: "Назва", item: "Код", qty: "Кількість", price: "Ціна", amount: "Сума" };

frappe.dom.set_style(`
.bf-tp-bar .bf-btn,.grid-custom-buttons .btn{white-space:nowrap;flex:none}
.hftp-dialog .modal-dialog{max-width:min(95vw,1600px);width:95vw}
.hftp-wrap{max-height:56vh;overflow:auto;border:1px solid var(--border-color);border-radius:8px}
.hftp-wrap table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
.hftp-wrap th{position:sticky;top:0;z-index:1;background:var(--subtle-fg,#f6f8fb);text-align:right;padding:6px 8px;font-weight:550;white-space:nowrap}
.hftp-wrap td{padding:4px 8px;text-align:right;border-top:1px solid var(--border-color);white-space:nowrap;vertical-align:middle}
.hftp-wrap th:nth-child(-n+3),.hftp-wrap td:nth-child(-n+3){text-align:left}
.hftp-wrap td.hftp-name{white-space:normal;min-width:320px;width:100%}
.hftp-wrap td.hftp-name span{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;line-height:1.35}
.hftp-wrap tr.off td{color:var(--text-light)}
.hftp-bar{display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap;margin-bottom:10px}
.hftp-bar .frappe-control{margin:0}
.hftp-bar .form-group{margin:0}
.hftp-bar .btn,.hftp-bar .form-control{height:30px;box-sizing:border-box}
.hftp-bar .btn{display:inline-flex;align-items:center}
.hftp-wrap input.hftp-cell,.hftp-wrap select.hftp-cell{width:100%;min-width:60px;text-align:right;border:1px solid transparent;border-radius:4px;padding:2px 6px;background:transparent;box-shadow:none;color:inherit;height:28px}
.hftp-wrap input.hftp-cell:hover,.hftp-wrap select.hftp-cell:hover{border-color:var(--border-color)}
.hftp-wrap input.hftp-cell:focus,.hftp-wrap select.hftp-cell:focus{border-color:var(--primary,#2f6fed);outline:none;background:var(--control-bg,#fff)}
.hftp-foot{display:flex;gap:18px;align-items:center;margin-top:10px;flex-wrap:wrap}
.hftp-sums{margin-left:auto;display:flex;gap:18px}
`, "hf-table-processing");

// a draft, or a posted document edited in place (core posted_edit), the same rule as the picker
beeone_app.table_processing.editable = (frm) =>
	frm.doc.docstatus === 0 || (frm.doc.docstatus === 1 && !!(frappe.model.beeone_posted_editable && frappe.model.beeone_posted_editable(frm.doc)));

// the tables of goods or services: a row with an item, a quantity and a price
beeone_app.table_processing.tables = (frm) =>
	(frm.meta.fields || []).filter((df) => {
		if (df.fieldtype !== "Table" || !df.options) return false;
		const meta = frappe.get_meta(df.options);
		return meta && ["item", "qty", "price"].every((f) => (meta.fields || []).some((x) => x.fieldname === f));
	});

// the plain values of a row of the form (no local state of the grid)
beeone_app.table_processing.copy_rows = (frm, table) =>
	(frm.doc[table] || []).map((row) => {
		const out = {};
		Object.keys(row).forEach((k) => {
			if (!k.startsWith("__") && typeof row[k] !== "function") out[k] = row[k];
		});
		return out;
	});

beeone_app.table_processing.open = function (frm, table) {
	if (!beeone_app.table_processing.editable(frm)) return;
	frappe
		.call({ method: `${beeone_app.table_processing.API}.context`, args: { doctype: frm.doctype, table } })
		.then((r) => {
			if (!r.message || !r.message.supported) return;
			const win = new beeone_app.table_processing.Window(frm, table, r.message);
			return win.call("apply").then(() => win.show());
		});
};

beeone_app.table_processing.Window = class {
	constructor(frm, table, ctx) {
		this.frm = frm;
		this.table = table;
		this.ctx = ctx;
		this.rows = beeone_app.table_processing.copy_rows(frm, table);
		this.checked = new Set();
		this.only_checked = false;
		this.params = {};
		this.controls = [];
		this.action = beeone_app.table_processing.ACTIONS[0][0];
	}

	// one action (or none: «apply») over the copy; the answer replaces the copy
	call(action, extra) {
		const checked = [...this.checked].sort((a, b) => a - b);
		return frappe
			.call({
				method: `${beeone_app.table_processing.API}.process`,
				args: Object.assign(
					{ doctype: this.frm.doctype, table: this.table, action, doc: this.frm.doc, rows: this.rows, selected: checked, params: this.params },
					extra || {}
				),
			})
			.then((r) => {
				const res = r.message;
				if (!res) return;
				// a deleted row shifts the indexes: the marks follow the rows that stay
				if (action === "delete_checked") this.checked = new Set();
				else if (action === "order_rows") this.checked = new Set();
				this.rows = res.rows;
				this.totals = res.totals || {};
				if (this.dialog) this.draw();
				(res.warnings || []).forEach((w) => frappe.show_alert({ message: w, indicator: "orange" }));
				return res;
			});
	}

	show() {
		const T = beeone_app.table_processing;
		this.dialog = new frappe.ui.Dialog({
			title: __(T.LABEL),
			size: "extra-large",
			fields: [{ fieldtype: "HTML", fieldname: "body" }],
			primary_action_label: __("ОК"),
			primary_action: () => this.commit(),
			secondary_action_label: __("Закрити"),
			secondary_action: () => this.dialog.hide(),
		});
		this.$body = this.dialog.fields_dict.body.$wrapper;
		this.$body.html(`<div class="hftp-bar"></div><div class="hftp-wrap"></div><div class="hftp-foot"></div>`);
		this.build_bar();
		this.draw();
		this.dialog.show();
	}

	build_bar() {
		const T = beeone_app.table_processing;
		const $bar = this.$body.find(".hftp-bar");
		this.action_control = frappe.ui.form.make_control({
			parent: $("<div>").appendTo($bar),
			df: {
				fieldtype: "Select", fieldname: "action", label: __("Дія"),
				options: T.ACTIONS.map(([value, label]) => ({ value, label: __(label) })),
				change: () => { this.action = this.action_control.get_value(); this.build_params(); },
			},
			render_input: true,
		});
		this.action_control.set_value(this.action);
		this.$params = $("<div class='hftp-bar' style='margin:0'>").appendTo($bar);
		this.$run = $(`<button class="btn btn-primary btn-sm">${__("Виконати")}</button>`).appendTo($bar).on("click", () => this.run());
		this.build_params();
	}

	build_params() {
		const T = beeone_app.table_processing;
		this.$params.empty();
		this.params = {};
		this.controls = [];
		(T.PARAMS[this.action] || []).forEach(([fieldname, fieldtype, options]) => {
			if (fieldname === "source_name") return; // made by build_source() once the kind of document is chosen
			let label = fieldname;
			if (options === "@doctype") options = this.frm.doctype;
			if (options === "@sources") options = [{ value: "", label: "" }].concat((this.ctx.source_doctypes || []).map((d) => ({ value: d.name, label: __(d.label) })));
				if (options === "@steps") options = T.ROUND_STEPS.join("\n");
			if (options === "@keys") options = this.ctx.order_keys.map((k) => ({ value: k, label: __(T.ORDER_LABELS[k] || k) }));
			label = {
				source_doctype: "Вид документа", source_name: "Документ", percent: "Відсоток", price_type: "Вид цін", amount: "Сума", step: "Округлити до",
				vat_rate: "Ставка ПДВ", uom: "Одиниця місць", key: "Упорядкувати за", descending: "За спаданням",
			}[fieldname] || fieldname;
			const control = frappe.ui.form.make_control({
				parent: $("<div>").appendTo(this.$params),
				df: { fieldtype, fieldname, label: __(label), options, reqd: 0, change: () => { this.params[fieldname] = control.get_value(); if (fieldname === "source_doctype") this.build_source(); } },
				render_input: true,
			});
			if (fieldtype === "Select" && fieldname === "step") control.set_value("1");
			if (fieldtype === "Select" && fieldname === "key") control.set_value("item_name");
			this.params[fieldname] = control.get_value();
			this.controls.push(control);
		});
		if (this.action === "add_from_document") this.build_source();
	}

	// the document of the chosen kind, filtered by the counterparty of this document when the source has that field
	build_source() {
		const kind = (this.ctx.source_doctypes || []).find((d) => d.name === this.params.source_doctype);
		const old = this.controls.find((c) => c.df.fieldname === "source_name");
		if (old) { old.$wrapper.parent().remove(); this.controls = this.controls.filter((c) => c !== old); }
		this.params.source_name = "";
		if (!kind) return;
		const counterparty = this.frm.doc.counterparty;
		const control = frappe.ui.form.make_control({
			parent: $("<div>").appendTo(this.$params),
			df: {
				fieldtype: "Link", fieldname: "source_name", label: __("Документ"), options: kind.name, reqd: 0,
				change: () => { this.params.source_name = control.get_value(); },
				get_query: () => ({ filters: kind.counterparty && counterparty ? { [kind.counterparty]: counterparty } : {} }),
			},
			render_input: true,
		});
		this.controls.push(control);
	}

	run() {
		this.controls.forEach((c) => { this.params[c.df.fieldname] = c.get_value(); });
		this.$run.prop("disabled", true);
		this.call(this.action).always(() => this.$run.prop("disabled", false));
	}

	draw() {
		// the coefficient says nothing when it is 1 everywhere
		const cols = this.ctx.columns.filter((c) => c.fieldname !== "conversion_factor" || this.rows.some((r) => flt(r.conversion_factor || 1) !== 1));
		const editable = this.ctx.edit_fields || [];
		const fmt = (row, c, i) => {
			const v = row[c.fieldname];
			if (editable.includes(c.fieldname)) {
				const esc = frappe.utils.escape_html;
				if (c.fieldname === "vat_rate")
					return `<select class="hftp-cell" data-i="${i}" data-f="vat_rate">${(this.ctx.vat_rates || []).map((x) => `<option value="${esc(x.name)}" ${x.name === v ? "selected" : ""}>${esc(x.vat_name || x.name)}</option>`).join("")}</select>`;
				const shown = ["Currency", "Float", "Percent"].includes(c.fieldtype) ? (v == null || v === "" ? "" : format_number(v, null, 2)) : v || "";
				return `<input class="hftp-cell" data-i="${i}" data-f="${c.fieldname}" value="${esc(String(shown))}">`;
			}
			if (c.fieldname === "item") {
					const t = frappe.utils.escape_html(row._item_title || v || "");
					return `<span title="${t}">${t}</span>`;
				}
			if (v == null || v === "") return "";
			if (["Currency", "Float", "Percent"].includes(c.fieldtype)) return format_number(v, null, 2);
			return frappe.utils.escape_html(String(v));
		};
		const head = cols.map((c) => `<th>${frappe.utils.escape_html(c.label)}</th>`).join("");
		const body = this.rows
			.map((row, i) => `<tr class="${this.checked.has(i) ? "" : "off"}"><td><input type="checkbox" data-i="${i}" ${this.checked.has(i) ? "checked" : ""}></td>
				<td>${i + 1}</td>${cols.map((c) => `<td class="${c.fieldname === "item" ? "hftp-name" : ""}">${fmt(row, c, i)}</td>`).join("")}</tr>`)
			.join("");
		this.$body.find(".hftp-wrap").html(`<table><thead><tr><th><input type="checkbox" class="hftp-all"></th><th>№</th>${head}</tr></thead><tbody>${body}</tbody></table>`);
		this.$body.find(".hftp-all").prop("checked", this.rows.length > 0 && this.checked.size === this.rows.length).on("change", (e) => {
			this.checked = e.target.checked ? new Set(this.rows.map((_, i) => i)) : new Set();
			this.draw();
		});
		// a typed cell: the server recounts the row with the handlers of the form, then the copy is redrawn
		this.$body.find(".hftp-cell").on("change", (e) => {
			const el = e.target;
			this.call("edit_row", { params: { index: Number(el.dataset.i), field: el.dataset.f, value: el.value } }).fail(() => this.draw());
		});
		this.$body.find("tbody input[type=checkbox]").on("change", (e) => {
			const i = Number(e.target.dataset.i);
			e.target.checked ? this.checked.add(i) : this.checked.delete(i);
			this.draw();
		});
		const sum = (f) => this.rows.filter((_, i) => !this.only_checked || this.checked.has(i)).reduce((s, r) => s + flt(r[f]), 0);
		const has = (f) => cols.some((c) => c.fieldname === f);
		this.$body.find(".hftp-foot").html(`<label><input type="checkbox" class="hftp-only" ${this.only_checked ? "checked" : ""}> ${__("Переносити в документ тільки відмічені позиції")}</label>
			<span class="hftp-sums">${has("vat_amount") ? `<span>${__("ПДВ")}: <b>${format_number(sum("vat_amount"), null, 2)}</b></span>` : ""}
			${has("total") ? `<span>${__("Всього")}: <b>${format_number(sum("total"), null, 2)}</b></span>` : ""}</span>`);
		this.$body.find(".hftp-only").on("change", (e) => { this.only_checked = e.target.checked; this.draw(); });
	}

	// «ОК»: the server drops the unchecked rows (if asked) and counts the totals of what stays; only then the form changes
	commit() {
		const frm = this.frm;
		this.call("apply", { only_checked: this.only_checked ? 1 : 0 }).then((res) => {
			if (!res) return;
			beeone_app.table_processing.write(frm, this.table, res);
			this.dialog.hide();
		});
	}
};

// the rows of the window into the form (the rows that stay keep their names; the new ones get local names)
beeone_app.table_processing.write = function (frm, table, res) {
	const df = frm.fields_dict[table].df;
	const old = frm.doc[table] || [];
	const rows = res.rows.map((x, i) => {
		const own = x.name && old.find((y) => y.name === x.name);
		const values = Object.assign({}, x);
		Object.keys(values).forEach((k) => { if (k.startsWith("_")) delete values[k]; });
		if (own) return Object.assign(own, values, { idx: i + 1 });
		const row = frappe.model.add_child(frm.doc, df.options, table);
		["name", "parent", "parentfield", "parenttype", "doctype"].forEach((f) => delete values[f]);
		return Object.assign(row, values, { idx: i + 1 });
	});
	old.filter((row) => !rows.includes(row) && row.name && locals[row.doctype]).forEach((row) => frappe.model.clear_doc(row.doctype, row.name));
	frm.doc[table] = rows;
	Object.keys(res.totals || {}).forEach((f) => { if (res.totals[f] != null) frm.doc[f] = res.totals[f]; });
	frm.dirty();
	frm.refresh_fields();
};

// the button in the toolbar of every table of goods or services; hidden where the form does not allow editing
$(document).on("form-refresh", (e, frm) => {
	try {
		const T = beeone_app.table_processing;
		if (!frm || !frm.fields_dict) return;
		const label = __(T.LABEL);
		let added = false;
		T.tables(frm).forEach((df) => {
			const control = frm.fields_dict[df.fieldname];
			const grid = control && control.grid;
			if (!grid) return;
			// grid.custom_buttons exists only after the first add_custom_button
			const buttons = grid.custom_buttons || {};
			const allowed = T.editable(frm) && (!grid.is_editable || grid.is_editable());
			if (!allowed) {
				buttons[label] && buttons[label].addClass("hidden");
				return;
			}
			if (!buttons[label]) {
				const button = grid.add_custom_button(label, () => T.open(frm, df.fieldname));
				(button || (grid.custom_buttons || {})[label]).attr("title", label);
				added = true;
			} else buttons[label].removeClass("hidden");
		});
		// the beeone table bar shows the custom buttons of the grid
		if (added && window.beeone && beeone.form && beeone.form.render_tp) setTimeout(() => beeone.form.render_tp(frm), 0);
	} catch (err) {
		console.error(err);
	}
});
