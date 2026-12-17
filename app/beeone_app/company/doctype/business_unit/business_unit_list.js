// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Business Unit list (KOM-076): hierarchy «групи → елементи», quick filters by type,
// marked ones hidden by default, sort by title, command «Створити групу».
// T-2938: the menu opens the list as «Склади», «Магазини» or «Підрозділи» (a fixed filter by unit_type): the list is
// named by its kind, and a new element takes the kind from the filter. Groups are common to the three kinds.
const BUSINESS_UNIT = "beeone_app.company.doctype.business_unit.business_unit";
const ADD_LABELS = {
	warehouse: __("Додати склад"),
	retail_store: __("Додати магазин"),
	department: __("Додати підрозділ"),
};
const LIST_TITLES = {
	warehouse: __("Склади"),
	retail_store: __("Магазини"),
	department: __("Підрозділи"),
};

frappe.listview_settings["Business Unit"] = {
	add_fields: ["title", "unit_type", "retail_price_type", "address", "is_group", "parent_business_unit", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",
	hierarchical: true,
	get_picker_contents: `${BUSINESS_UNIT}.get_picker_contents`,

	// the list is named by the kind it is filtered to
	refresh(listview) {
		const kind = listview.get_filter_value && listview.get_filter_value("unit_type");
		const title = LIST_TITLES[kind] || __("Структурні одиниці");
		listview.page.set_title(title);
		// the window of the shell is named by the kind too (one window per DocType, several menu items)
		window.beeone && beeone.shell && beeone.shell.windows && beeone.shell.windows.retitle_list("Business Unit", title);
		// a new unit takes the kind of the list it is created in
		listview.make_new_doc = () => frappe.new_doc("Business Unit", LIST_TITLES[kind] ? { unit_type: kind, create_context: { unit_type: kind } } : {});
		if (ADD_LABELS[kind] && listview.page.btn_primary && !listview.page.btn_primary.hasClass("hide")) {
			listview.page.set_primary_action({ label: ADD_LABELS[kind], short_label: __("Add") }, () => listview.make_new_doc(), "plus");
		}
		// marked for deletion are hidden by default, also when the menu applied the kind (the filters of the kind come first)
		if (!listview._unit_defaults) {
			listview._unit_defaults = true;
			if (!listview.get_filter_value("deletion_mark")) listview.filter_area.add([["Business Unit", "deletion_mark", "=", 0]]);
		}
	},

	onload(listview) {
		frappe.call({
			method: `${BUSINESS_UNIT}.get_quick_filters`,
			callback(r) {
				// a list of one kind needs no switch to another kind
				if (listview.get_filter_value("unit_type")) return;
				(r.message || []).forEach((q) => {
					listview.page.add_inner_button(
						q.label,
						() => {
							listview.filter_area.remove("unit_type");
							listview.filter_area.add([["Business Unit", "unit_type", "=", q.filters.unit_type]]);
						},
						__("Quick filters")
					);
				});
			},
		});
		listview.page.add_inner_button(__("Створити групу"), () => {
			frappe.call({
				method: `${BUSINESS_UNIT}.new_group_defaults`,
				callback(r) {
					frappe.new_doc("Business Unit", r.message || { is_group: 1 });
				},
			});
		});
	},

	// Picker: not marked ones
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};
