// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// POS Register list (ROZ-044): store, warehouse, device and the shift state; filters by organization and store.
const POS_REGISTER = "hivefirm.retail.doctype.pos_register.pos_register";
const SHIFT_STATES = { open: "Open", closing: "Closing", close_error: "Close Error", closed: "Closed" };
const SHIFT_COLORS = { open: "green", closing: "orange", close_error: "red", closed: "gray" };

frappe.listview_settings["POS Register"] = {
	add_fields: ["title", "organization", "store", "warehouse", "fiscal_device", "deletion_mark"],
	hide_name_column: true,
	order_by: "title asc",
	// the registers marked for deletion are hidden
	filters: [["deletion_mark", "=", 0]],

	// The shift state is computed: one call for the rows on the page.
	refresh(listview) {
		const names = (listview.data || []).map((d) => d.name);
		if (!names.length) return;
		frappe.call({
			method: `${POS_REGISTER}.shift_states_of`,
			args: { registers: names },
			callback: (r) => {
				const states = r.message || {};
				listview.$result.find(".list-row-container").each(function (i) {
					const doc = listview.data[i];
					if (!doc) return;
					const state = states[doc.name] || "closed";
					const label = __(SHIFT_STATES[state] || "Closed");
					const $subject = $(this).find(".list-subject");
					$subject.find(".hivefirm-shift-state").remove();
					$subject.append(
						` <span class="hivefirm-shift-state indicator-pill ${SHIFT_COLORS[state]} ellipsis">${label}</span>`
					);
				});
			},
		});
	},

	// Picker: title and store; not marked for deletion.
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},
};
