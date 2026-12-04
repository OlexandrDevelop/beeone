// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.listview_settings["Counterparty Access Group"] = {
	add_fields: ["access_group_name", "comment", "deletion_mark"],
	hide_name_column: true,
	order_by: "access_group_name asc",

	onload(listview) {
		listview.page.add_action_item(__("Counterparties of Group"), () => {
			const selected = listview.get_checked_items();
			if (selected.length !== 1) {
				frappe.msgprint(__("Select one access group"));
				return;
			}
			frappe.call({
				method: "beeone_app.counterparties.api.counterparties_of_group",
				args: { access_group: selected[0].name },
				callback(r) {
					frappe.route_options = r.message;
					frappe.set_route("List", "Counterparty");
				},
			});
		});
	},

	// Форма вибору: лише не позначені на видалення; одна колонка «Найменування».
	// Обмеження за правами користувача додає KNT-053.
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},

	// Колонка «Кількість контрагентів» — розрахункова.
	onload_post_render(listview) {
		frappe.call({
			method: "beeone_app.counterparties.api.access_group_list_data",
			callback(r) {
				const counts = {};
				(r.message || []).forEach((row) => (counts[row.name] = row.counterparties_count));
				listview.$result.find(".list-row-container").each(function () {
					const name = $(this).find("[data-name]").first().attr("data-name");
					if (name in counts) {
						$(this).find(".list-row-col:last").after(
							$("<span class='list-row-col ellipsis'>").text(
								__("Counterparties Count") + ": " + counts[name]
							)
						);
					}
				});
			},
		});
	},
};
