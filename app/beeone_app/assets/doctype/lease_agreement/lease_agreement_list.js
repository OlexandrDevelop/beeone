// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Lease Agreement list (MAI-018): title, kind, lessor, object, start, end, state; filters — organization, kind, «Діючі».
// The state comes from the server (posted receipts and returns) and is cached on the loaded rows.
const LA_LIST = "beeone_app.assets.doctype.lease_agreement.lease_agreement.";

const LA_STATES = {
	not_received: [__("Не отримано"), "gray"],
	leased: [__("В оренді"), "green"],
	returned: [__("Повернено"), "blue"],
};

frappe.listview_settings["Lease Agreement"] = {
	add_fields: ["title", "lease_kind", "counterparty", "object_name", "start_date", "end_date", "organization"],
	hide_name_column: true,
	get_indicator(doc) {
		const [label, color] = LA_STATES[doc.__state] || [__("Не отримано"), "gray"];
		return [label, color, ""];
	},
	onload(listview) {
		const organization = frappe.meta.get_docfield("Lease Agreement", "organization");
		if (organization) organization.in_standard_filter = 1;

		listview.page.add_inner_button(__("Діючі"), () => {
			frappe.call({ method: `${LA_LIST}active_filter` }).then((r) => {
				(r.message || []).forEach(([dt, field, cond, value]) => listview.filter_area.add(dt, field, cond, value));
			});
		});
	},
	refresh(listview) {
		const rows = (listview.data || []).filter((d) => d.__state === undefined);
		if (!rows.length) return;
		frappe
			.call({ method: `${LA_LIST}get_states`, args: { names: rows.map((d) => d.name) } })
			.then((r) => {
				const states = r.message || {};
				let changed = false;
				rows.forEach((d) => {
					d.__state = states[d.name] ? states[d.name].state : "not_received";
					changed = true;
				});
				if (changed) listview.render_list();
			});
	},
};
