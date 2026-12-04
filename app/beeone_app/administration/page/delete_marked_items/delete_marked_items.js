// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Видалення позначених об'єктів» (docs/адміністрування/видалення-позначених.md): пошук позначених,
// кількість блокуючих посилань, видалення (вибірково або всіх), таблиця «Не вдалося видалити».
frappe.provide("beeone_app.delete_marked_items");

frappe.pages["delete_marked_items"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Видалення позначених об'єктів"),
		single_column: true,
	});
	beeone_app.delete_marked_items.page = new beeone_app.delete_marked_items.Page(page);
};

beeone_app.delete_marked_items.API = "beeone_app.administration.page.delete_marked_items.delete_marked_items.";

beeone_app.delete_marked_items.Page = class {
	constructor(page) {
		this.page = page;
		this.items = [];
		this.object_types = this.page.add_field({ fieldname: "object_types", label: __("Види об'єктів"), fieldtype: "MultiSelectList",
			get_data: (txt) => frappe.db.get_link_options("DocType", txt) });
		this.mode = this.page.add_field({ fieldname: "mode", label: __("Режим"), fieldtype: "Select",
			options: [{ value: "manual", label: __("Вибірково") }, { value: "all", label: __("Автоматично всі позначені") }], default: "manual" });
		this.page.set_primary_action(__("Знайти позначені"), () => this.find());
		this.page.set_secondary_action(__("Видалити"), () => this.remove());
		$(this.page.body).addClass("hf-dmi").append(`<div class="hf-dmi-list" style="margin:15px"></div><div class="hf-dmi-result" style="margin:15px"></div>`);
		this.$list = $(this.page.body).find(".hf-dmi-list");
		this.$result = $(this.page.body).find(".hf-dmi-result");
	}

	types() {
		return (this.object_types.get_value() || []).map((v) => (typeof v === "string" ? v : v.value));
	}

	find() {
		frappe.call({
			method: beeone_app.delete_marked_items.API + "get_marked_items",
			args: { object_types: JSON.stringify(this.types()) },
			freeze: true,
			callback: (r) => {
				this.items = r.message || [];
				this.render_list();
			},
		});
	}

	render_list() {
		const esc = frappe.utils.escape_html;
		const rows = this.items
			.map(
				(it, i) =>
					`<tr><td><input type="checkbox" class="hf-dmi-check" data-idx="${i}" ${it.delete_flag ? "checked" : "disabled"}></td><td>${esc(it.object_type)}</td><td>${esc(it.object_name)}</td><td>${it.blocking_refs}</td></tr>`
			)
			.join("");
		this.$list.html(
			this.items.length
				? `<table class="table table-bordered"><thead><tr><th></th><th>${__("Вид")}</th><th>${__("Об'єкт")}</th><th>${__("Блокуючих посилань")}</th></tr></thead><tbody>${rows}</tbody></table>`
				: `<p class="text-muted">${__("Позначених на видалення об'єктів не знайдено")}</p>`
		);
	}

	remove() {
		const manual = this.mode.get_value() !== "all";
		const picked = manual
			? this.$list.find(".hf-dmi-check:checked").map((_, el) => this.items[+el.dataset.idx]).get()
			: [];
		if (manual && !picked.length) {
			frappe.msgprint(__("Не вибрано жодного об'єкта для видалення"));
			return;
		}
		frappe.confirm(__("Видалити позначені об'єкти? Дію не можна скасувати."), () => {
			frappe.call({
				method: beeone_app.delete_marked_items.API + "delete_marked_items",
				args: {
					mode: manual ? "selected" : "all",
					items: manual ? JSON.stringify(picked) : null,
					object_types: JSON.stringify(this.types()),
				},
				freeze: true,
				callback: (r) => this.show_result(r.message || {}),
			});
		});
	}

	show_result(res) {
		const esc = frappe.utils.escape_html;
		const failed = (res.failed || [])
			.map((f) => `<tr><td>${esc(f.object_type)}</td><td>${esc(f.object_name)}</td><td>${esc(f.reason)}</td></tr>`)
			.join("");
		this.$result.html(
			`<p class="hf-dmi-summary">${esc(res.message || "")}</p>` +
				(failed
					? `<h5>${__("Не вдалося видалити")}</h5><table class="table table-bordered hf-dmi-failed"><thead><tr><th>${__("Вид")}</th><th>${__("Об'єкт")}</th><th>${__("Причина")}</th></tr></thead><tbody>${failed}</tbody></table>`
					: "")
		);
		this.find();
	}
};
