// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Перевірка цілісності обліку» (docs/адміністрування/перевірка-регістрів.md): параметри «Регістр», «З місяця»,
// «Виправити підсумки», запуск і таблиця розбіжностей.
frappe.provide("beeone_app.register_integrity_check");

frappe.pages["register_integrity_check"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Перевірка цілісності обліку"),
		single_column: true,
	});
	beeone_app.register_integrity_check.page = new beeone_app.register_integrity_check.Page(page);
};

beeone_app.register_integrity_check.API = "beeone_app.administration.page.register_integrity_check.register_integrity_check.";

beeone_app.register_integrity_check.Page = class {
	constructor(page) {
		this.page = page;
		this.make();
		frappe.call({
			method: beeone_app.register_integrity_check.API + "get_registers",
			callback: (r) => {
				this.controls.register.set_options(["", ...(r.message || [])]);
			},
		});
	}

	make() {
		const field = (df) => this.page.add_field(df);
		this.controls = {
			register: field({ fieldname: "register", label: __("Регістр"), fieldtype: "Select", options: "" }),
			from_month: field({ fieldname: "from_month", label: __("З місяця (РРРР-ММ)"), fieldtype: "Data" }),
			fix_totals: field({ fieldname: "fix_totals", label: __("Виправити підсумки"), fieldtype: "Check" }),
		};
		this.page.set_primary_action(__("Перевірити"), () => this.run());
		$(this.page.body).addClass("hf-ric").append(`<div class="hf-ric-result" style="margin:15px"></div>`);
		this.$result = $(this.page.body).find(".hf-ric-result");
	}

	values() {
		return {
			register: this.controls.register.get_value() || "",
			from_month: this.controls.from_month.get_value() || "",
			fix_totals: this.controls.fix_totals.get_value() ? 1 : 0,
		};
	}

	run() {
		frappe.call({
			method: beeone_app.register_integrity_check.API + "run_check",
			args: this.values(),
			freeze: true,
			callback: (r) => this.show(r.message || {}),
		});
	}

	show(res) {
		const esc = frappe.utils.escape_html;
		const rows = (res.issues || [])
			.map((i) => `<tr><td>${esc(i.register)}</td><td>${esc(i.check)}</td><td>${esc(i.subject)}</td><td>${esc(i.detail)}</td></tr>`)
			.join("");
		this.$result.html(
			`<p class="hf-ric-summary">${__("Перевірено регістрів: {0}. Розбіжностей: {1}. Виправлено підсумків: {2}.", [
				(res.checked || []).length,
				res.issue_count || 0,
				res.fixed || 0,
			])}</p>` +
				(rows
					? `<table class="table table-bordered hf-ric-issues"><thead><tr><th>${__("Регістр")}</th><th>${__("Перевірка")}</th><th>${__("Об'єкт")}</th><th>${__("Розбіжність")}</th></tr></thead><tbody>${rows}</tbody></table>`
					: `<p class="text-muted">${__("Розбіжностей не знайдено")}</p>`)
		);
	}
};
