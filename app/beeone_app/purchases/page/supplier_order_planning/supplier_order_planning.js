// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Розрахунок потреб та замовлень» (ZAK-07, docs/закупівлі/формування-замовлень.md): the parameters, «Розрахувати» builds the table
// of the demand, «Створити замовлення» creates a draft Supplier Order per supplier from the selected rows.
frappe.provide("beeone_app.purchases");

const PLANNING = "beeone_app.purchases.page.supplier_order_planning.supplier_order_planning";

frappe.pages["supplier-order-planning"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Формування замовлень постачальникам"), single_column: true });
	new beeone_app.purchases.OrderPlanning(page);
};

beeone_app.purchases.OrderPlanning = class OrderPlanning {
	constructor(page) {
		this.page = page;
		this.rows = [];
		this.make();
	}

	make() {
		this.$body = $(this.page.main).addClass("hf-order-planning");
		this.form = new frappe.ui.FieldGroup({
			parent: $('<div class="hf-order-planning-params"></div>').appendTo(this.$body),
			fields: [
				{ fieldname: "organization", label: __("Організація"), fieldtype: "Link", options: "Organization", reqd: 1, onchange: () => this.reset() },
				{ fieldname: "warehouse", label: __("Склад"), fieldtype: "Link", options: "Business Unit", onchange: () => this.reset() },
				{ fieldname: "date_to", label: __("Горизонт планування"), fieldtype: "Date", reqd: 1, default: frappe.datetime.add_days(frappe.datetime.get_today(), 7), onchange: () => this.reset() },
				{ fieldname: "consider_expected", label: __("Враховувати очікувані надходження"), fieldtype: "Check", default: 1, onchange: () => this.reset() },
				{ fieldname: "item", label: __("Номенклатура"), fieldtype: "Link", options: "Item", onchange: () => this.reset() },
				{ fieldname: "default_supplier", label: __("Постачальник за замовчуванням"), fieldtype: "Link", options: "Counterparty", onchange: () => this.assign_supplier() },
			],
		});
		this.form.make();
		// the main organization of the user, else the one of the settings
		frappe.xcall(`${PLANNING}.get_defaults`).then((values) => {
			if (values && values.organization && !this.form.get_value("organization")) this.form.set_value("organization", values.organization);
		});
		this.page.set_primary_action(__("Розрахувати"), () => this.calculate());
		this.page.set_secondary_action(__("Створити замовлення"), () => this.create_orders());
		this.$result = $('<div class="hf-order-planning-result"></div>').appendTo(this.$body);
	}

	params() {
		const values = this.form.get_values(true) || {};
		return Object.assign({}, values, { item: values.item ? [values.item] : [], demand_sources: ["customer_orders", "min_stock"] });
	}

	reset() {
		this.rows = [];
		this.$result.empty();
	}

	assign_supplier() {
		const supplier = this.form.get_value("default_supplier");
		if (!this.rows.length) return;
		this.rows.forEach((row) => {
			if (!row.counterparty) row.counterparty = supplier || null;
		});
		this.render();
	}

	calculate() {
		const params = this.params();
		if (!params.organization) {
			frappe.msgprint(__("Не заповнено поле „Організація“"));
			return;
		}
		return frappe.xcall(`${PLANNING}.calculate`, { params }).then((rows) => {
			this.rows = rows;
			this.render();
		});
	}

	render() {
		if (!this.rows.length) {
			this.$result.html(`<p class="text-muted">${__("Потреби немає")}</p>`);
			return;
		}
		const head = ["Створити", "Номенклатура", "Потреба", "Вільний залишок", "Очікується", "До замовлення", "Одиниця виміру", "Постачальник", "Ціна", "Дата отримання"];
		const body = this.rows
			.map(
				(row, i) =>
					`<tr data-i="${i}"><td><input type="checkbox" class="hf-sel" ${row.selected ? "checked" : ""}></td>` +
					`<td>${frappe.utils.escape_html(row.item_name || row.item)}</td>` +
					`<td>${row.demand_qty}</td><td>${row.free_qty}</td><td>${row.expected_qty}</td>` +
					`<td><input type="number" step="any" class="hf-qty form-control input-xs" value="${row.order_qty}"></td>` +
					`<td>${frappe.utils.escape_html(row.uom || "")}</td><td>${frappe.utils.escape_html(row.counterparty || "")}</td>` +
					`<td>${row.price}</td><td>${row.receipt_date || ""}</td></tr>`
			)
			.join("");
		this.$result.html(
			`<table class="table table-bordered"><thead><tr>${head.map((h) => `<th>${__(h)}</th>`).join("")}</tr></thead><tbody>${body}</tbody></table>`
		);
		this.$result.find(".hf-sel").on("change", (e) => {
			this.rows[$(e.target).closest("tr").data("i")].selected = e.target.checked ? 1 : 0;
		});
		this.$result.find(".hf-qty").on("change", (e) => {
			this.rows[$(e.target).closest("tr").data("i")].order_qty = parseFloat(e.target.value) || 0;
		});
	}

	create_orders() {
		if (!this.rows.length) {
			frappe.msgprint(__("Спочатку виконайте розрахунок"));
			return;
		}
		return frappe.xcall(`${PLANNING}.create_orders`, { params: this.params(), rows: this.rows }).then((result) => {
			const links = (result.created || []).map((name) => `<a href="/app/supplier-order/${encodeURIComponent(name)}">${frappe.utils.escape_html(name)}</a>`);
			const lines = (result.messages || []).map((m) => frappe.utils.escape_html(m));
			frappe.msgprint({ title: __("Створені замовлення"), message: [...links, ...lines].join("<br>") || __("Замовлень не створено") });
		});
	}
};
