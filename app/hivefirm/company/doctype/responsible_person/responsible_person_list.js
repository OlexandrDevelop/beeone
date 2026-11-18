// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма списку (KOM-156): Організація, Вид, ПІБ, Посада, Діє з; сортування за організацією та «Діє з» (спадаюче);
// групування за організацією, відбір за видом. Підсвічується запис, що діє сьогодні (is_current).
// Форма вибору: Вид, ПІБ, Діє з; позначені на видалення приховані.
const RESPONSIBLE = "hivefirm.company.responsible";

frappe.listview_settings["Responsible Person"] = {
	add_fields: [
		"organization",
		"responsible_kind",
		"person_name",
		"position_name",
		"valid_from",
		"deletion_mark",
	],
	hide_name_column: true,
	order_by: "organization asc, valid_from desc",
	group_by: "organization",

	filters: [["deletion_mark", "=", 0]],

	onload(listview) {
		listview.hivefirm_current = new Set();
		listview.page.add_inner_button?.(__("Current Only"), () => {
			if (listview.hivefirm_current.size) {
				listview.filter_area.add([[listview.doctype, "name", "in", [...listview.hivefirm_current]]]);
			}
		});
	},

	refresh(listview) {
		frappe.call({
			method: `${RESPONSIBLE}.current_names`,
			callback: (r) => {
				listview.hivefirm_current = new Set(r.message || []);
				listview.$result?.find(".list-row-container").each((_, el) => {
					const name = $(el).find("[data-name]").first().attr("data-name");
					$(el).toggleClass("hivefirm-current", listview.hivefirm_current.has(name));
					$(el).css("font-weight", listview.hivefirm_current.has(name) ? "600" : "");
				});
			},
		});
	},

	// Індикатор «Діє» — запис, що діє сьогодні (найбільша «Діє з» не пізніше сьогодні для організації і виду).
	get_indicator(doc) {
		const current = cur_list && cur_list.hivefirm_current;
		if (current && current.has(doc.name)) {
			return [__("Current"), "green", "name,in," + doc.name];
		}
		if (doc.valid_from > frappe.datetime.get_today()) {
			return [__("Future"), "blue", "valid_from,>," + frappe.datetime.get_today()];
		}
	},

	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};
