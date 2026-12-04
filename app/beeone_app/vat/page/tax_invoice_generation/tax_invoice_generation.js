// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

const TIG_METHOD = "beeone_app.vat.page.tax_invoice_generation.tax_invoice_generation.";

frappe.pages["tax-invoice-generation"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Формування податкових накладних"),
		single_column: true,
	});
	const state = { fields: {}, events: [], reconciliation: [], layout: null };
	wrapper.tax_invoice_generation = state;

	const body = $(page.body);
	const params = $('<div class="tig-params"></div>').appendTo(body);
	const table = $('<div class="tig-table"></div>').appendTo(body);
	const recon = $('<div class="tig-reconciliation"></div>').appendTo(body);

	const money = (v) => format_currency(v || 0);
	const th = (columns) => columns.map((c) => `<th data-fieldname="${c.fieldname}">${__(c.label)}</th>`).join("");

	function render_events() {
		const columns = state.layout.columns;
		const rows = state.events
			.map((row) => {
				const cells = columns
					.map((c) => {
						const v = row[c.fieldname];
						if (c.fieldname === "selected") return `<td><input type="checkbox" data-event="${frappe.utils.escape_html(row.event_document)}" ${v ? "checked" : ""}></td>`;
						if (["base", "vat_amount", "estimated_penalty"].includes(c.fieldname)) return `<td>${money(v)}</td>`;
						return `<td>${frappe.utils.escape_html(v == null ? "" : v)}</td>`;
					})
					.join("");
				// rows past the registration deadline are shown in red
				return `<tr class="${row.overdue ? "text-danger" : ""}">${cells}</tr>`;
			})
			.join("");
		table.html(`<table class="table table-bordered"><thead><tr>${th(columns)}</tr></thead><tbody>${rows}</tbody></table>`);
		table.find("input[type=checkbox][data-event]").on("change", function () {
			const row = state.events.find((e) => e.event_document === $(this).data("event"));
			if (row) row.selected = this.checked ? 1 : 0;
		});
	}

	// «Виконати»: the invoices of the selected events (docs/пдв/формування-пн.md, step 2); the result goes to the column «Примітка»
	function execute() {
		const f = filters();
		const chosen = state.events.filter((e) => e.selected);
		if (!chosen.length) return frappe.msgprint(__("Не вибрано жодної події"));
		frappe.call({
			method: TIG_METHOD + "execute",
			args: {
				organization: f.organization,
				events: chosen.map((e) => ({ event_document_type: e.event_document_type, event_document: e.event_document })),
				mode: state.fields.mode && state.fields.mode.get_value(),
				after: state.fields.after && state.fields.after.get_value(),
			},
			freeze: true,
			callback: (r) => {
				const notes = Object.fromEntries((r.message || []).map((x) => [x.event_document, x.note]));
				state.events.forEach((e) => (e.note = notes[e.event_document] || e.note));
				render_events();
				frappe.show_alert({ message: __("Виконано"), indicator: "green" });
			},
		});
	}
	page.set_primary_action(__("Виконати"), execute);
	page.add_inner_button(__("Заповнити"), () => reload());

	function render_reconciliation() {
		recon.empty();
		if (!state.reconciliation.length) return;
		const columns = state.layout.reconciliation_columns;
		const rows = state.reconciliation
			.map((row) => {
				const cells = columns
					.map((c) =>
						c.fieldname === "vat_amount"
							? `<td>${money(row.vat_amount)}</td>`
							: `<td>${frappe.utils.escape_html(row[c.fieldname] || "")}</td>`
					)
					.join("");
				return `<tr>${cells}</tr>`;
			})
			.join("");
		recon.html(
			`<h5>${__("Вхідні ПН: звірка з ЄРПН")}</h5>` +
				`<table class="table table-bordered"><thead><tr>${th(columns)}</tr></thead><tbody>${rows}</tbody></table>`
		);
	}

	function filters() {
		const v = (n) => state.fields[n] && state.fields[n].get_value();
		return { organization: v("organization"), date_from: v("date_from"), date_to: v("date_to"), counterparty: v("counterparty") };
	}

	function reload() {
		const f = filters();
		if (!f.organization || !f.date_from || !f.date_to) return;
		frappe.call({
			method: TIG_METHOD + "fill_events",
			args: f,
			callback: (r) => {
				state.events = r.message || [];
				render_events();
			},
		});
		frappe.call({
			method: TIG_METHOD + "reconcile_incoming",
			args: { organization: f.organization, date_from: f.date_from, date_to: f.date_to },
			callback: (r) => {
				state.reconciliation = r.message || [];
				render_reconciliation();
			},
		});
	}

	frappe.call({
		method: TIG_METHOD + "get_layout",
		callback: (r) => {
			state.layout = r.message;
			state.layout.parameters.forEach((p) => {
				const field = frappe.ui.form.make_control({
					parent: params,
					df: {
						fieldname: p.fieldname,
						label: __(p.label),
						fieldtype: p.options ? "Select" : ["date_from", "date_to"].includes(p.fieldname) ? "Date" : "Link",
						options: p.options ? p.options.join("\n") : p.fieldname === "organization" ? "Organization" : "Counterparty",
						reqd: p.required ? 1 : 0,
						default: p.default,
						change: reload,
					},
					render_input: true,
				});
				if (p.default) field.set_value(p.default);
				state.fields[p.fieldname] = field;
			});
			render_events();
		},
	});
};
