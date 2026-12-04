// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Cash Box list (KOM-085): organization filter, marked ones hidden, sort by organization then title,
// «Залишок» and «Ліміт» only for a reader of the report «Залишки грошових коштів».
var CASH_BOX = "beeone_app.company.doctype.cash_box.cash_box";

frappe.listview_settings["Cash Box"] = {
	add_fields: ["title", "organization", "currency", "cashier", "cash_limit", "deletion_mark"],
	hide_name_column: true,
	order_by: "organization asc, title asc",

	onload(listview) {
		if (!listview.filter_area.exists(["Cash Box", "deletion_mark", "=", 1]) && !frappe.route_options) {
			listview.filter_area.add([["Cash Box", "deletion_mark", "=", 0]]);
		}
	},

	refresh(listview) {
		const names = (listview.data || []).map((d) => d.name);
		if (!names.length || !frappe.model.can_read("Cash Balance Report")) return;
		frappe.call({
			method: `${CASH_BOX}.get_list_extra`,
			args: { names },
			callback(r) {
				const extra = r.message || {};
				if (!Object.keys(extra).length) return;
				listview.data.forEach((d) => Object.assign(d, { _extra: extra[d.name] }));
				listview.$result.find(".list-row-container").each(function (i) {
					const e = listview.data[i] && listview.data[i]._extra;
					if (!e) return;
					$(this)
						.find(".list-row-col:last")
						.after(
							`<div class="list-row-col hidden-xs"><span title="${__("Cash Box Balance")}">${format_currency(e.balance)}</span> / ` +
								`<span title="${__("Cash Box Limit")}">${format_currency(e.cash_limit)}</span></div>`
						);
				});
			},
		});
	},

	// Picker: not marked, by organization and currency of the document
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};
