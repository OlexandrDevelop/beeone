// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Customer Order list (PRD-039): % paid and % shipped, quick filters; no state of the order (T-2778).
// The rows are limited by the server (own orders for a sales manager without the right «Бачити чужі продажі»,
// User Permissions by organizations and counterparty access groups).
frappe.provide("beeone_app.sales");

frappe.listview_settings["Customer Order"] = {
	add_fields: ["document_amount", "currency", "counterparty", "responsible", "docstatus", "deletion_mark"],
	// newest first: by date, then by time
	order_by: "posting_date desc, posting_time desc",

	onload(listview) {
		// «Лише мої»
		listview.page.add_inner_button(__("Лише мої"), () => {
			listview.filter_area.remove("owner");
			listview.filter_area.add([["Customer Order", "owner", "=", frappe.session.user]]);
		});
		listview.page.add_inner_button(__("Усі замовлення"), () => listview.filter_area.remove("owner"));

		// quick filters: the counterparty is a standard filter of the platform (in_standard_filter); the state of the
		// order is not shown (T-2778), the indicator is the one of the posting;
		// a second field of the same name filtered nothing (UI-010-1), so only the responsible is added here
		["responsible"].forEach((fieldname) => {
			listview.page.add_field({
				fieldname,
				label: __(frappe.meta.get_label("Customer Order", fieldname)),
				fieldtype: "Link",
				options: frappe.meta.get_docfield("Customer Order", fieldname).options,
				change() {
					const value = this.get_value();
					listview.filter_area.remove(fieldname);
					if (value) listview.filter_area.add([["Customer Order", fieldname, "=", value]]);
				},
			});
		});
	},
};
