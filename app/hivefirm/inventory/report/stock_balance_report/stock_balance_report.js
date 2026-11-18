frappe.query_reports["Stock Balance Report"] = {
	filters: [
		{ fieldname: "date_from", label: __("Period From"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start(),
			on_change: () => {
				const report = frappe.query_report;
				const from = report.get_filter_value("date_from");
				const to = report.get_filter_value("date_to");
				if (from && to && from > to) report.set_filter_value("date_to", from);
			} },
		{ fieldname: "date_to", label: __("Period To"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: "organization", label: __("Organization"), fieldtype: "MultiSelectList", options: "Organization",
			get_data: (txt) => frappe.db.get_link_options("Organization", txt) },
		{ fieldname: "warehouse", label: __("Warehouse"), fieldtype: "MultiSelectList", options: "Business Unit",
			get_data: (txt) => frappe.db.get_link_options("Business Unit", txt, { unit_type: ["in", ["warehouse", "retail_store"]], is_group: 0 }) },
		{ fieldname: "item", label: __("Item"), fieldtype: "MultiSelectList", options: "Item",
			get_data: (txt) => frappe.db.get_link_options("Item", txt),
			on_change: () => {
				const report = frappe.query_report;
				const single = (report.get_filter_value("item") || []).length === 1;
				["item_variant", "batch"].forEach((name) => {
					const field = report.get_filter(name);
					if (!field) return;
					field.toggle(single);
					if (!single) report.set_filter_value(name, "");
				});
			} },
		{ fieldname: "item_variant", label: __("Item Variant"), fieldtype: "Link", options: "Item Variant", hidden: 1,
			get_query: () => ({ filters: { item: (frappe.query_report.get_filter_value("item") || [])[0] } }) },
		{ fieldname: "batch", label: __("Batch"), fieldtype: "Link", options: "Item Batch", hidden: 1,
			get_query: () => ({ filters: { item: (frappe.query_report.get_filter_value("item") || [])[0] } }) },
		{ fieldname: "category", label: __("Item Category"), fieldtype: "Link", options: "Item Category" },
		{ fieldname: "only_nonzero", label: __("Only Non-zero"), fieldtype: "Check", default: 1 },
		{ fieldname: "show_cost", label: __("Show Cost"), fieldtype: "Check", default: 1 },
		{ fieldname: "show_reserve", label: __("Show Reserve"), fieldtype: "Check", default: 1 },
		{ fieldname: "display_uom", label: __("Display Unit"), fieldtype: "Select", options: "Базова\nОдиниця зберігання номенклатури", default: "Базова" },
		{ fieldname: "display_currency", label: __("Display Currency"), fieldtype: "Link", options: "Currency" },
	],
	onload(report) {
		// show_reserve needs the option «Резервування запасів»; show_cost needs the right «Бачити собівартість».
		frappe.call({ method: "frappe.client.get_value", args: { doctype: "HiveFirm Settings", fieldname: "use_reservation" } })
			.then((r) => {
				if (r && r.message && !r.message.use_reservation) {
					report.get_filter("show_reserve").toggle(false);
					report.set_filter_value("show_reserve", 0);
				}
			}).catch(() => {});
		if (!frappe.user.has_role("Бачити собівартість") && !frappe.user.has_role("Administrator")) {
			report.get_filter("show_cost").toggle(false);
			report.set_filter_value("show_cost", 0);
		}
	},
};
