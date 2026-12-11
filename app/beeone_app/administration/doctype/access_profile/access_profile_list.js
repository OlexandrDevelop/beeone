// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

frappe.listview_settings["Access Profile"] = {
	add_fields: ["profile_name", "description", "is_supplied", "deletion_mark"],
	hide_name_column: true,
	order_by: "profile_name asc",

	// «Показувати позначені на видалення» — вимкнено за замовчуванням.
	onload(listview) {
		if (!listview.filter_area.get().some((f) => f[1] === "deletion_mark")) {
			listview.filter_area.add([["Access Profile", "deletion_mark", "=", 0]]);
		}
		listview.page.add_inner_button?.(__("Show Marked for Deletion"), () => {
			listview.filter_area.remove("deletion_mark");
			listview.filter_area.add([["Access Profile", "deletion_mark", "=", 1]]);
		});
	},

	// Постачається — піктограма.
	formatters: {
		is_supplied(value) {
			return value ? `<span class="indicator-pill green">${__("Supplied")}</span>` : "";
		},
	},

	// Форма вибору: лише не позначені на видалення; колонки «Найменування», «Опис».
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},

	// «Кількість груп доступу» — розрахункова, не зберігається: рахується по Access Group.
	onload_post_render(listview) {
		frappe.call({
			method: "frappe.client.get_list",
			args: {
				doctype: "Access Group",
				fields: ["profile", { COUNT: "name", as: "groups_count" }],
				group_by: "profile",
				limit_page_length: 0,
			},
			callback(r) {
				const counts = {};
				(r.message || []).forEach((row) => (counts[row.profile] = row.groups_count));
				listview.$result.find(".list-row-container").each(function () {
					const name = $(this).find("[data-name]").first().attr("data-name");
					$(this).find(".list-row-col:last").after(
						$("<span class='list-row-col ellipsis'>").text(
							__("Access Groups Count") + ": " + (counts[name] || 0)
						)
					);
				});
			},
		});
	},
};
