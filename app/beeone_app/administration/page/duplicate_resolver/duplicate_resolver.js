// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Заміна дублів контрагентів» (docs/адміністрування/заміна-дублів-контрагентів.md): пошук груп дублів за
// ЄДРПОУ / ІПН / найменуванням, вибір основного, заміна посилань. Журнал — звіт «Журнал заміни дублів».
frappe.provide("beeone_app.duplicate_resolver");

frappe.pages["duplicate_resolver"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Заміна дублів контрагентів"),
		single_column: true,
	});
	beeone_app.duplicate_resolver.page = new beeone_app.duplicate_resolver.Page(page);
};

beeone_app.duplicate_resolver.API = "beeone_app.administration.page.duplicate_resolver.duplicate_resolver.";

beeone_app.duplicate_resolver.Page = class {
	constructor(page) {
		this.page = page;
		this.rows = [];
		this.criteria = page.add_field({ fieldname: "criteria", label: __("Критерій"), fieldtype: "Select", default: "edrpou",
			options: [{ value: "edrpou", label: __("ЄДРПОУ/РНОКПП") }, { value: "itn", label: __("ІПН") }, { value: "name", label: __("Найменування") }, { value: "all", label: __("Усі") }] });
		this.fill_empty = page.add_field({ fieldname: "fill_empty", label: __("Доповнити порожні поля основного"), fieldtype: "Check", default: 1 });
		this.merge_children = page.add_field({ fieldname: "merge_children", label: __("Перенести договори й контакти"), fieldtype: "Check", default: 1 });
		page.set_primary_action(__("Знайти дублі"), () => this.find());
		page.set_secondary_action(__("Замінити"), () => this.merge());
		$(page.body).addClass("hf-dup").append(`<div class="hf-dup-list" style="margin:15px"></div><div class="hf-dup-result" style="margin:15px"></div>`);
		this.$list = $(page.body).find(".hf-dup-list");
		this.$result = $(page.body).find(".hf-dup-result");
	}

	find() {
		frappe.call({
			method: beeone_app.duplicate_resolver.API + "find_duplicates",
			args: { criteria: this.criteria.get_value() },
			freeze: true,
			callback: (r) => {
				this.rows = (r.message || {}).duplicate_groups || [];
				this.render();
			},
		});
	}

	render() {
		const esc = frappe.utils.escape_html;
		const body = this.rows
			.map(
				(row, i) =>
					`<tr><td>${row.group_no}</td><td><input type="radio" name="main-${row.group_no}" class="hf-dup-main" data-idx="${i}" ${row.is_main ? "checked" : ""}></td><td>${esc(row.counterparty)}</td><td>${esc(row.match_reason)}</td><td>${row.ref_count}</td></tr>`
			)
			.join("");
		this.$list.html(
			this.rows.length
				? `<table class="table table-bordered"><thead><tr><th>${__("Група")}</th><th>${__("Основний")}</th><th>${__("Контрагент")}</th><th>${__("Збіг")}</th><th>${__("Посилань")}</th></tr></thead><tbody>${body}</tbody></table>`
				: `<p class="text-muted">${__("Дублів не знайдено")}</p>`
		);
		this.$list.find(".hf-dup-main").on("change", (e) => {
			const idx = +e.target.dataset.idx;
			const group = this.rows[idx].group_no;
			this.rows.forEach((r) => {
				if (r.group_no === group) r.is_main = 0;
			});
			this.rows[idx].is_main = 1;
		});
	}

	merge() {
		if (!this.rows.length) {
			frappe.msgprint(__("Немає груп дублів для заміни"));
			return;
		}
		frappe.confirm(__("Замінити дублі основним контрагентом? Дублі буде позначено на видалення."), () => {
			frappe.call({
				method: beeone_app.duplicate_resolver.API + "merge_duplicates",
				args: {
					duplicate_groups: JSON.stringify(this.rows),
					criteria: this.criteria.get_value(),
					fill_empty: this.fill_empty.get_value() ? 1 : 0,
					merge_children: this.merge_children.get_value() ? 1 : 0,
				},
				freeze: true,
				callback: (r) => {
					this.$result.text((r.message || {}).message || "");
					this.find();
				},
			});
		});
	}
};
