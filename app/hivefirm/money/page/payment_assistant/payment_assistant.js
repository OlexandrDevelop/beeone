// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

const PA_METHOD = "hivefirm.money.page.payment_assistant.payment_assistant.";

frappe.pages["payment_assistant"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Payment Assistant"), single_column: true });
	const state = { rows: [], fields: {} };
	wrapper.payment_assistant = state;

	const body = $(page.body);
	const params = $('<div class="payment-assistant-params"></div>').appendTo(body);
	const table = $('<div class="payment-assistant-table"></div>').appendTo(body);
	const totals = $('<div class="payment-assistant-totals"></div>').appendTo(body);

	const money = (v) => format_currency(v || 0);

	function render_table(layout) {
		table.empty();
		const head = layout.columns.map((c) => `<th data-fieldname="${c.fieldname}">${__(c.label)}</th>`).join("");
		const rows = state.rows
			.map((row, i) => {
				const cells = layout.columns
					.map((c) => {
						if (c.fieldname === "selected")
							return `<td><input type="checkbox" data-idx="${i}" data-field="selected" ${row.selected ? "checked" : ""}></td>`;
						if (c.fieldname === "to_pay")
							return `<td><input type="number" step="0.01" data-idx="${i}" data-field="to_pay" value="${row.to_pay || 0}"></td>`;
						if (c.fieldname === "overdue") return `<td>${row.overdue ? "&#9679;" : ""}</td>`;
						const v = row[c.fieldname];
						return `<td>${c.fieldtype === "Currency" ? money(v) : frappe.utils.escape_html(v || "")}</td>`;
					})
					.join("");
				return `<tr class="${row.overdue ? "text-danger" : ""}">${cells}</tr>`;
			})
			.join("");
		table.html(`<table class="table table-bordered"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table>`);
		table.find("input").on("change", function () {
			const row = state.rows[$(this).data("idx")];
			row[$(this).data("field")] = this.type === "checkbox" ? (this.checked ? 1 : 0) : flt(this.value);
			refresh_totals();
		});
	}

	function refresh_totals() {
		const v = (n) => state.fields[n] && state.fields[n].get_value();
		if (!v("organization") || !v("bank_account")) return;
		frappe.call({
			method: PA_METHOD + "get_totals",
			args: { organization: v("organization"), bank_account: v("bank_account"), rows: state.rows },
			callback: (r) => {
				totals.html(
					`<div>${__("Залишок на рахунку")}: <b>${money(r.message.balance)}</b></div>` +
						`<div>${__("Після платежів")}: <b>${money(r.message.after_payments)}</b></div>`
				);
			},
		});
	}

	function reload() {
		const v = (n) => state.fields[n].get_value();
		const sources = state.fields.sources.get_value();
		if (!sources || !sources.length) {
			frappe.msgprint(__("Виберіть хоча б одне джерело"));
			return;
		}
		frappe.call({
			method: PA_METHOD + "get_rows",
			args: { params: { organization: v("organization"), due_date: v("due_date"), bank_account: v("bank_account"), sources } },
			callback: (r) => {
				state.rows = r.message.rows;
				render_table(state.layout);
				refresh_totals();
			},
		});
	}

	frappe.call(PA_METHOD + "get_layout").then((lr) => {
		const layout = (state.layout = lr.message);
		frappe.call(PA_METHOD + "get_defaults").then((dr) => {
			const d = dr.message;
			const make = (df) => {
				const f = frappe.ui.form.make_control({ df, parent: params, render_input: true });
				f.set_value(d[df.fieldname]);
				state.fields[df.fieldname] = f;
				return f;
			};
			make({
				fieldname: "organization", label: __("Організація"), fieldtype: "Link", options: "Organization", reqd: 1,
				hidden: layout.show_organization ? 0 : 1,
				change: () => {
					const org = state.fields.organization.get_value();
					if (!org) return;
					frappe.call({
						method: PA_METHOD + "on_organization_change",
						args: { organization: org },
						callback: (r) => {
							state.fields.bank_account.set_value(r.message.bank_account);
							reload();
						},
					});
				},
			});
			make({
				fieldname: "due_date", label: __("Сплатити до"), fieldtype: "Date", reqd: 1,
				change: () => {
					const val = state.fields.due_date.get_value();
					if (val && val < frappe.datetime.get_today()) {
						frappe.msgprint(__("Дата сплати не може бути раніше сьогодні"));
						state.fields.due_date.set_value(d.due_date);
						return;
					}
					reload();
				},
			});
			make({
				fieldname: "bank_account", label: __("Банківський рахунок"), fieldtype: "Link", options: "Bank Account", reqd: 1,
				get_query: () => ({
					filters: {
						owner_type: "organization",
						owner: state.fields.organization.get_value(),
						currency: frappe.boot.hivefirm_settings && frappe.boot.hivefirm_settings.accounting_currency || "UAH",
						is_closed: 0,
						deletion_mark: 0,
					},
				}),
				change: () => {
					refresh_totals();
				},
			});
			make({
				fieldname: "sources", label: __("Джерела"), fieldtype: "MultiCheck", reqd: 1,
				options: layout.sources.map((s) => ({ value: s.value, label: __(s.label), checked: 1 })),
				columns: 3,
				on_change: reload,
			});
			reload();
		});
	});
};
