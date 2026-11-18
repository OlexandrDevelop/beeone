frappe.query_reports["Warehouse Stock Report"] = {
	filters: [
		{ fieldname: "date", label: __("Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: "warehouse", label: __("Warehouse"), fieldtype: "MultiSelectList", options: "Business Unit",
			get_data: (txt) => frappe.db.get_link_options("Business Unit", txt, { unit_type: ["in", ["warehouse", "retail_store"]], is_group: 0 }),
			on_change: () => {
				// A bin of a warehouse that is no longer selected is dropped.
				const report = frappe.query_report;
				const warehouses = report.get_filter_value("warehouse") || [];
				const bins = report.get_filter_value("bin") || [];
				if (!bins.length || !warehouses.length) return;
				frappe.db.get_list("Storage Bin", { filters: { name: ["in", bins], warehouse: ["in", warehouses] }, fields: ["name"], limit: 0 })
					.then((rows) => {
						const kept = rows.map((r) => r.name);
						if (kept.length !== bins.length) report.set_filter_value("bin", kept);
					});
			} },
		{ fieldname: "bin", label: __("Storage Bin"), fieldtype: "MultiSelectList", options: "Storage Bin",
			get_data: (txt) => {
				const warehouses = frappe.query_report.get_filter_value("warehouse") || [];
				const filters = warehouses.length ? { warehouse: ["in", warehouses] } : {};
				return frappe.db.get_link_options("Storage Bin", txt, filters);
			} },
		{ fieldname: "item", label: __("Item"), fieldtype: "MultiSelectList", options: "Item",
			get_data: (txt) => frappe.db.get_link_options("Item", txt),
			on_change: () => {
				// The batch belongs to a single item: it is available for one item only.
				const report = frappe.query_report;
				const single = (report.get_filter_value("item") || []).length === 1;
				const field = report.get_filter("batch");
				if (!field) return;
				field.toggle(single);
				if (!single) report.set_filter_value("batch", "");
			} },
		{ fieldname: "category", label: __("Item Category"), fieldtype: "Link", options: "Item Category" },
		{ fieldname: "batch", label: __("Batch"), fieldtype: "Link", options: "Item Batch", hidden: 1,
			get_query: () => ({ filters: { item: (frappe.query_report.get_filter_value("item") || [])[0] } }) },
		{ fieldname: "show_bins", label: __("Show Bins"), fieldtype: "Check", default: 1 },
		{ fieldname: "show_pending", label: __("Show Pending"), fieldtype: "Check", default: 0 },
		{ fieldname: "only_nonzero", label: __("Only Non-zero"), fieldtype: "Check", default: 1 },
		{ fieldname: "display_uom", label: __("Display Unit"), fieldtype: "Select", options: "Базова\nОдиниця зберігання", default: "Базова" },
	],
	onload(report) {
		// show_bins needs the option «Комірки складів»; show_pending needs «Ордерна схема складів».
		frappe.call({ method: "frappe.client.get_value", args: { doctype: "HiveFirm Settings", fieldname: ["use_storage_bins", "use_order_scheme"] } })
			.then((r) => {
				const settings = (r && r.message) || {};
				if (!settings.use_storage_bins) {
					report.get_filter("show_bins").toggle(false);
					report.set_filter_value("show_bins", 0);
				}
				if (!settings.use_order_scheme) {
					report.get_filter("show_pending").toggle(false);
					report.set_filter_value("show_pending", 0);
				}
			}).catch(() => {});
	},
};
