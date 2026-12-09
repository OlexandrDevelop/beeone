frappe.query_reports["Trial Balance"] = {
	filters: [
		{ fieldname: "period_from", label: __("Period From"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
		{ fieldname: "period_to", label: __("Period To"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
		{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
		{
			fieldname: "account", label: __("Account"), fieldtype: "Link", options: "Management Account",
			get_query: () => ({ filters: { deletion_mark: 0 } }),
			on_change: () => frappe.query_reports["Trial Balance"].apply_subconto_types(),
		},
		{ fieldname: "subconto_type_1", label: __("Subconto Type 1"), fieldtype: "Link", options: "DocType", hidden: 1 },
		{ fieldname: "subconto_1", label: __("Subconto 1"), fieldtype: "Dynamic Link", get_options: () => frappe.query_report.get_filter_value("subconto_type_1") },
		{ fieldname: "subconto_type_2", label: __("Subconto Type 2"), fieldtype: "Link", options: "DocType", hidden: 1 },
		{ fieldname: "subconto_2", label: __("Subconto 2"), fieldtype: "Dynamic Link", get_options: () => frappe.query_report.get_filter_value("subconto_type_2") },
		{ fieldname: "subconto_type_3", label: __("Subconto Type 3"), fieldtype: "Link", options: "DocType", hidden: 1 },
		{ fieldname: "subconto_3", label: __("Subconto 3"), fieldtype: "Dynamic Link", get_options: () => frappe.query_report.get_filter_value("subconto_type_3") },
		{ fieldname: "subconto_levels", label: __("Subconto Levels"), fieldtype: "Select", options: "0\n1\n2\n3", default: "1", reqd: 1 },
		{ fieldname: "show", label: __("Show"), fieldtype: "Select", options: "Обороти\nТільки сальдо\nОбороти і сальдо", default: "Обороти і сальдо", reqd: 1 },
		// «Сума» off: the quantity and the currency amount only
		{ fieldname: "with_amount", label: __("With Amount"), fieldtype: "Check", default: 1 },
		{ fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
		{ fieldname: "show_off_balance", label: __("Show Off-Balance"), fieldtype: "Check", default: 0 },
		{ fieldname: "only_with_movement", label: __("Only With Movement"), fieldtype: "Check", default: 0 },
	],
	// Report variants: preset filters applied from the menu.
	variants: {
		"За рахунками": { subconto_levels: "0" },
		"З субконто": { subconto_levels: "1" },
		"По одному рахунку": { subconto_levels: "3" },
		"Розрахунки з контрагентами": { subconto_levels: "2" },
	},
	// Subconto types come from the account's subconto table (shared ones for a group); filters of unavailable ones are hidden.
	apply_subconto_types() {
		const report = frappe.query_report;
		const account = report.get_filter_value("account");
		const set = (types) => [1, 2, 3].forEach((i) => {
			const type = types[i - 1] || "";
			report.set_filter_value(`subconto_type_${i}`, type);
			report.set_filter_value(`subconto_${i}`, "");
			const field = report.get_filter(`subconto_${i}`);
			if (field) field.toggle(!!type);
		});
		if (!account) return set([]);
		frappe.call({
			method: "beeone_app.finance.report.trial_balance.trial_balance.get_subconto_types",
			args: { account },
			callback: (r) => set(r.message || []),
		});
	},
	onload(report) {
		["entries", "corr"].forEach((mode) =>
			report.page.add_inner_button(mode === "entries" ? __("Entries") : __("Correspondence"), () => (this.drill_mode = mode), __("Drilldown"))
		);
		Object.entries(this.variants).forEach(([label, values]) => {
			report.page.add_inner_button(__(label), () => {
				Object.entries(values).forEach(([name, value]) => report.set_filter_value(name, value));
				report.refresh();
			}, __("Variant"));
		});
	},
	// FIN-344: presentation, control rows and drill-down.
	drill_mode: "entries",
	account_types: null,
	load_account_types() {
		if (this.account_types) return;
		this.account_types = {};
		frappe.db.get_list("Management Account", { fields: ["name", "account_type"], limit: 0 }).then((rows) => {
			(rows || []).forEach((r) => (this.account_types[r.name] = r.account_type));
			frappe.query_report && frappe.query_report.refresh();
		});
	},
	// The account row a row belongs to (a subconto row has none of its own) and the presentations of the subconto rows above it.
	row_key(index) {
		const data = frappe.query_report.data;
		const row = data[index];
		if (!row) return null;
		if (row.registrar !== undefined) return null; // a row «Документ-реєстратор»: the platform opens its document
		if (row.account) return { account: row.account, path: [] };
		if (row.is_total) return null;
		const key = { path: [row.subconto_type === "Currency" ? null : row.subconto].filter(Boolean) };
		if (row.subconto_type === "Currency") key.currency = row.subconto;
		let indent = row.indent;
		for (let i = index - 1; i >= 0; i--) {
			const above = data[i];
			if (above.account) {
				key.account = above.account;
				return key;
			}
			if (above.subconto_type !== "Currency" && above.indent < indent) {
				key.path.unshift(above.subconto);
				indent = above.indent;
			}
		}
		return null;
	},
	// «warning»: an active account with a credit balance or a passive one with a debit balance (the platform does not check the sign).
	row_style(data) {
		if (!data) return "";
		if (data.is_group || data.is_total || data.bold) return "bold";
		const report = frappe.query_report, rows = report.data || [];
		const index = rows.indexOf(data);
		const key = index >= 0 ? this.row_key(index) : null;
		const type = key && this.account_types && this.account_types[key.account];
		if (type === "active" && flt(data.closing_credit) > 0) return "warning";
		if (type === "passive" && flt(data.closing_debit) > 0) return "warning";
		return "";
	},
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		const style = frappe.query_reports["Trial Balance"].row_style(data);
		if (style === "bold") value = `<b>${value}</b>`;
		else if (style === "warning" && /^closing_/.test(column.fieldname || "")) {
			value = `<span class="text-warning" data-style="warning" style="color: var(--orange-600); font-weight: bold">${value}</span>`;
		}
		return value;
	},
	// Control rows: «Обороти Дт = Обороти Кт», «Σ Сальдо Дт = Σ Сальдо Кт», closing = opening + turnover (green / red).
	show_checks() {
		const report = frappe.query_report;
		frappe.call({
			method: "beeone_app.finance.report.trial_balance.checks.run",
			args: { filters: report.get_filter_values() },
			callback: (r) => {
				const color = { green: "var(--green-600)", red: "var(--red-600)" };
				const lines = (r.message || []).map((c) => {
					const text = c.skipped
						? `${__(c.label)}: ${__("not checked with a filter on account, subconto or currency")}`
						: `${__(c.label)}: ${c.ok ? __("OK") : __("Difference") + " " + format_currency(c.difference || 0)}${
								c.errors && c.errors.length ? " (" + c.errors.length + " " + __("rows") + ")" : ""
						  }`;
					return `<div style="color: ${color[c.color] || "var(--text-muted)"}" data-check="${c.name}">${text}</div>`;
				});
				report.page.main.find(".tb-checks").remove();
				report.page.main.find(".report-wrapper").before(`<div class="tb-checks" style="padding: 8px 15px">${lines.join("")}</div>`);
			},
		});
	},
	after_datatable_render(datatable_obj) {
		const self = frappe.query_reports["Trial Balance"];
		self.load_account_types();
		self.show_checks();
		const wrapper = $(datatable_obj.wrapper || frappe.query_report.datatable.wrapper);
		wrapper.off("dblclick.tb").on("dblclick.tb", ".dt-cell", function () {
			const index = cint($(this).attr("data-row-index"));
			const column = frappe.query_report.columns[cint($(this).attr("data-col-index")) - 1];
			if (column) self.drill(index, column.fieldname);
		});
	},
	drill(index, fieldname) {
		const report = frappe.query_report;
		const key = this.row_key(index);
		if (!key || !/^(quantity_|currency_amount_)?(turnover|opening|closing)_/.test(fieldname)) return;
		frappe.call({
			method: "beeone_app.finance.report.trial_balance.drilldown.drilldown",
			args: { row_key: key, column: fieldname, filters: report.get_filter_values(), mode: this.drill_mode },
			callback: (r) => r.message && this.show_drilldown(r.message),
		});
	},
	// Document of an entry: type and name.
	open_registrar(doctype, name) {
		frappe.call({
			method: "beeone_app.finance.report.trial_balance.drilldown.drilldown",
			args: { row_key: { registrar_type: doctype, registrar: name }, column: "registrar", filters: {} },
			callback: (r) => r.message && frappe.set_route("Form", r.message.doctype, r.message.name),
		});
	},
	show_drilldown(result) {
		const esc = frappe.utils.escape_html;
		const rows = result.rows || [];
		let head, body;
		if (result.kind === "entries") {
			head = ["Date", "Document", "Debit", "Credit", "Amount"];
			body = rows.map((r) => [
				esc(r.posting_date), `<a data-doctype="${esc(r.registrar_type)}" data-name="${esc(r.registrar)}">${esc(r.registrar_type)} ${esc(r.registrar)}</a>`,
				esc(r.debit_account), esc(r.credit_account), format_currency(r.amount),
			]);
		} else if (result.kind === "corr") {
			head = ["Account", "Corresponding Account", "Turnover Debit", "Turnover Credit"];
			body = rows.map((r) => [esc(r.account), esc(r.corr_account), format_currency(r.debit), format_currency(r.credit)]);
		} else {
			head = ["Subconto", "Opening Debit", "Opening Credit", "Turnover Debit", "Turnover Credit", "Closing Debit", "Closing Credit"];
			body = rows.map((r) => [esc(r.subconto), ...["opening_debit", "opening_credit", "turnover_debit", "turnover_credit", "closing_debit", "closing_credit"].map((f) => format_currency(r[f] || 0))]);
		}
		const d = new frappe.ui.Dialog({ title: __("Drilldown"), size: "extra-large", fields: [{ fieldtype: "HTML", fieldname: "table" }] });
		const table = `<table class="table table-bordered"><thead><tr>${head.map((h) => `<th>${__(h)}</th>`).join("")}</tr></thead><tbody>${body
			.map((cells) => `<tr>${cells.map((c) => `<td>${c}</td>`).join("")}</tr>`)
			.join("")}</tbody></table>${result.truncated ? `<p class="text-muted">${__("Only the first rows are shown")}</p>` : ""}`;
		d.fields_dict.table.$wrapper.html(table);
		d.fields_dict.table.$wrapper.on("click", "a[data-name]", (e) => this.open_registrar($(e.currentTarget).data("doctype"), $(e.currentTarget).data("name")));
		d.show();
	},
};
