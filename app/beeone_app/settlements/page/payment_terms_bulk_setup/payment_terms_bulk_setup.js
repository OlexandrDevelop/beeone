// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// «Масове налаштування умов оплати» (docs/взаєморозрахунки/масове-налаштування-умов-оплати.md, T-2779): the selection
// of the contracts, the payment terms and the credit line to set, «Переглянути» (what changes) and «Застосувати».
frappe.provide("beeone_app.payment_terms_bulk_setup");

frappe.pages["payment_terms_bulk_setup"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Payment Terms Bulk Setup"), single_column: true });
	beeone_app.payment_terms_bulk_setup.page = new beeone_app.payment_terms_bulk_setup.Page(page);
};

beeone_app.payment_terms_bulk_setup.API = "beeone_app.settlements.page.payment_terms_bulk_setup.payment_terms_bulk_setup.";

beeone_app.payment_terms_bulk_setup.Page = class {
	constructor(page) {
		this.page = page;
		const add = (fieldname, label, fieldtype, options) => page.add_field({ fieldname, label: __(label), fieldtype, options });
		this.selection = {
			counterparty: add("counterparty", "Counterparty", "Link", "Counterparty"),
			segment: add("segment", "Counterparty Segment", "Link", "Counterparty Segment"),
			contract_kind: add("contract_kind", "Contract Kind", "Select", [
				{ value: "", label: "" },
				...["with_customer", "with_supplier", "with_commission_agent", "with_consignor", "other"].map((value) => ({ value, label: __(value) })),
			]),
			settlement_currency: add("settlement_currency", "Settlement Currency", "Link", "Currency"),
			organization: add("organization", "Organization", "Link", "Organization"),
		};
		$(this.page.body).append(`<div class="hf-ptbs" style="margin:15px"><div class="hf-ptbs-form"></div><div class="hf-ptbs-result"></div></div>`);
		this.form = new frappe.ui.FieldGroup({
			parent: $(this.page.body).find(".hf-ptbs-form"),
			fields: [
				{ fieldname: "payment_terms", label: __("Payment Terms"), fieldtype: "Link", options: "Payment Terms" },
				{ fieldtype: "Section Break", label: __("Credit Line") },
				{ fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
				{ fieldname: "credit_limit", label: __("Credit Limit"), fieldtype: "Currency" },
				{ fieldname: "control_mode", label: __("Control Mode"), fieldtype: "Select",
					options: [{ value: "", label: "" }, ...["no_control", "warning", "block"].map((value) => ({ value, label: __(value) }))] },
				{ fieldtype: "Column Break" },
				{ fieldname: "control_overdue", label: __("Control Overdue"), fieldtype: "Check" },
				{ fieldname: "allowed_overdue_days", label: __("Allowed Overdue Days"), fieldtype: "Int" },
				{ fieldname: "valid_from", label: __("Valid From"), fieldtype: "Date" },
				{ fieldname: "valid_to", label: __("Valid To"), fieldtype: "Date" },
			],
		});
		this.form.make();
		this.$result = $(this.page.body).find(".hf-ptbs-result");
		this.page.set_primary_action(__("Preview"), () => this.preview());
		this.page.set_secondary_action(__("Apply"), () => this.apply());
	}

	args() {
		const selection = {};
		Object.entries(this.selection).forEach(([k, f]) => (selection[k] = f.get_value() || null));
		return { selection: JSON.stringify(selection), changes: JSON.stringify(this.form.get_values(true) || {}) };
	}

	preview() {
		frappe.call({
			method: beeone_app.payment_terms_bulk_setup.API + "preview",
			args: this.args(),
			freeze: true,
			callback: (r) => this.render_preview(r.message || []),
		});
	}

	render_preview(rows) {
		const esc = frappe.utils.escape_html;
		const body = rows
			.map((r) => `<tr class="${r.changed ? "" : "text-muted"}"><td>${esc(r.counterparty)}</td><td><a href="/app/counterparty-contract/${encodeURIComponent(r.contract)}">${esc(r.contract_name)}</a></td><td>${r.changes.map(esc).join("<br>")}</td></tr>`)
			.join("");
		const changed = rows.filter((r) => r.changed).length;
		this.$result.html(
			rows.length
				? `<p>${esc(__("Contracts: {0}, will change: {1}", [rows.length, changed]))}</p><table class="table table-bordered"><thead><tr><th>${esc(__("Counterparty"))}</th><th>${esc(__("Contract"))}</th><th>${esc(__("What changes"))}</th></tr></thead><tbody>${body}</tbody></table>`
				: `<p class="text-muted">${esc(__("No contracts found"))}</p>`
		);
	}

	apply() {
		frappe.confirm(__("Apply the changes to the selected contracts?"), () => {
			frappe.call({
				method: beeone_app.payment_terms_bulk_setup.API + "apply",
				args: this.args(),
				freeze: true,
				callback: (r) => {
					const res = r.message || {};
					const esc = frappe.utils.escape_html;
					const errors = (res.errors || []).map((e) => `<li>${esc(e.contract)}: ${esc(e.message)}</li>`).join("");
					this.$result.html(
						`<p>${esc(__("Changed: {0}, without changes: {1}, errors: {2}", [(res.changed || []).length, (res.unchanged || []).length, (res.errors || []).length]))}</p>` +
							(errors ? `<ul>${errors}</ul>` : "")
					);
				},
			});
		});
	}
};
