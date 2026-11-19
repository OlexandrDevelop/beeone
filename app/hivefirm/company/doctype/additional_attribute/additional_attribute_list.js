// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Additional Attribute (sets) list (KOM-151): title, scope, computed attributes count;
// filter by scope; search by code and title.
const ATTRIBUTE_SET = "hivefirm.company.doctype.additional_attribute.additional_attribute";

frappe.listview_settings["Additional Attribute"] = {
	add_fields: ["code", "title", "scope", "disabled", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",
	filters: [["deletion_mark", "=", 0]],

	// «Кількість реквізитів» is computed on the server and not stored.
	onload_post_render(listview) {
		const names = (listview.data || []).map((d) => d.name);
		if (!names.length) return;
		frappe.call({
			method: `${ATTRIBUTE_SET}.get_attributes_counts`,
			args: { names },
			callback(r) {
				const counts = r.message || {};
				listview.$result.find(".list-row-container").each(function () {
					const name = $(this).find("[data-name]").first().attr("data-name");
					$(this).find(".list-row-col:last").after(
						$("<span class='list-row-col ellipsis'>").text(
							__("Attributes Count") + ": " + (counts[name] || 0)
						)
					);
				});
			},
		});
	},

	// Picker: sets of the opener's scope, not disabled.
	get_form_link_filters(doctype, frm) {
		const filters = { disabled: 0, deletion_mark: 0 };
		if (frm && frm.doc && frm.doc.scope) filters.scope = frm.doc.scope;
		return filters;
	},
};
