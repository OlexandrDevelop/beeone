frappe.query_reports["Stock Reservations Report"] = {
	filters: [
		{ fieldname: "date", label: __("Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
		{ fieldname: "warehouse", label: __("Warehouse"), fieldtype: "MultiSelectList", options: "Business Unit",
			get_data: (txt) => frappe.db.get_link_options("Business Unit", txt, { unit_type: ["in", ["warehouse", "retail_store"]], is_group: 0 }) },
		{ fieldname: "customer_order", label: __("Customer Order"), fieldtype: "MultiSelectList", options: "Customer Order",
			// only orders in the open states (not the groups «Завершене» / «Скасоване»)
			get_data: (txt) => frappe.call({
				method: "hivefirm.inventory.report.stock_reservations_report.stock_reservations_report.get_open_orders",
				args: { txt },
			}).then((r) => r.message || []) },
		{ fieldname: "counterparty", label: __("Counterparty"), fieldtype: "Link", options: "Counterparty" },
		{ fieldname: "item", label: __("Item"), fieldtype: "MultiSelectList", options: "Item",
			get_data: (txt) => frappe.db.get_link_options("Item", txt) },
		{ fieldname: "responsible", label: __("Responsible"), fieldtype: "Link", options: "Employee" },
		{ fieldname: "only_shortage", label: __("Only Shortage"), fieldtype: "Check", default: 0 },
	],
};
