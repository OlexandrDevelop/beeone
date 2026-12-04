// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Customer Order list (PRD-039): indicator by the state colour, % paid and % shipped, quick filters.
// The rows are limited by the server (own orders for a sales manager without the right «Бачити чужі продажі»,
// User Permissions by organizations and counterparty access groups).
frappe.provide("beeone_app.sales");

beeone_app.sales.CUSTOMER_ORDER_LIST = "beeone_app.sales.doctype.customer_order.customer_order_list";

frappe.listview_settings["Customer Order"] = {
	add_fields: ["order_state", "document_amount", "currency", "counterparty", "responsible", "docstatus", "deletion_mark"],
	// newest first: by date, then by time
	order_by: "posting_date desc, posting_time desc",

	get_indicator(doc) {
		const color = (beeone_app.sales.customer_order_colors || {})[doc.order_state] || "gray";
		const title = (beeone_app.sales.customer_order_titles || {})[doc.order_state] || doc.order_state;
		return [__(title), beeone_app.sales.indicator_color(color), "order_state,=," + doc.order_state];
	},

	onload(listview) {
		frappe.call({
			method: `${beeone_app.sales.CUSTOMER_ORDER_LIST}.get_list_settings`,
			callback(r) {
				const settings = r.message || {};
				beeone_app.sales.customer_order_colors = settings.state_colors || {};
				beeone_app.sales.customer_order_titles = settings.state_titles || {};
				listview.refresh();
			},
		});

		// «Лише мої»
		listview.page.add_inner_button(__("Лише мої"), () => {
			listview.filter_area.remove("owner");
			listview.filter_area.add([["Customer Order", "owner", "=", frappe.session.user]]);
		});
		listview.page.add_inner_button(__("Усі замовлення"), () => listview.filter_area.remove("owner"));

		// quick filters: the counterparty and the state are standard filters of the platform (in_standard_filter);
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

// frappe indicator colours are names; a state colour is hex, so a hex value is mapped to the nearest name
beeone_app.sales.indicator_color = function (color) {
	if (!/^#/.test(color)) return color;
	const value = parseInt(color.slice(1), 16);
	const [r, g, b] = [(value >> 16) & 255, (value >> 8) & 255, value & 255];
	if (Math.abs(r - g) < 24 && Math.abs(g - b) < 24) return "gray";
	if (r >= g && r >= b) return g > 130 ? "orange" : "red";
	if (g >= r && g >= b) return "green";
	return "blue";
};
