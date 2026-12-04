frappe.query_reports["Serial Number History"] = {
	filters: [
		{ fieldname: "variant", label: __("Report Variant"), fieldtype: "Select",
			options: ["Історія номера", "Номери на складі", "Відвантажені контрагенту"], default: "Історія номера" },
		{ fieldname: "serial_number", label: __("Serial Number"), fieldtype: "Link", options: "Serial Number",
			get_query: () => {
				const item = frappe.query_report.get_filter_value("item");
				return item ? { filters: { item } } : {};
			},
			on_change: () => {
				// choosing a serial number fills in its item
				const report = frappe.query_report;
				const serial_number = report.get_filter_value("serial_number");
				if (!serial_number) return;
				frappe.db.get_value("Serial Number", serial_number, "item").then((r) => {
					const item = r.message && r.message.item;
					if (item && report.get_filter_value("item") !== item) {
						report.set_filter_value("item", item);
					}
				});
			} },
		{ fieldname: "item", label: __("Item"), fieldtype: "Link", options: "Item",
			on_change: () => {
				// changing the item clears a serial number of another item
				const report = frappe.query_report;
				const serial_number = report.get_filter_value("serial_number");
				const item = report.get_filter_value("item");
				if (!serial_number) return;
				frappe.db.get_value("Serial Number", serial_number, "item").then((r) => {
					if (r.message && r.message.item !== item) {
						report.set_filter_value("serial_number", "");
					}
				});
			} },
		{ fieldname: "date_from", label: __("Period From"), fieldtype: "Date" },
		{ fieldname: "date_to", label: __("Period To"), fieldtype: "Date", default: frappe.datetime.get_today() },
		{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
		{ fieldname: "warehouse", label: __("Warehouse"), fieldtype: "Link", options: "Business Unit",
			get_query: () => ({ filters: { unit_type: ["in", ["warehouse", "retail_store"]], is_group: 0 } }) },
	],
	// current state is highlighted in the header row; an unusual transition is yellow (docs "Оформлення")
	formatter(value, row, column, data, default_formatter) {
		let text = default_formatter(value, row, column, data);
		if (!data) return text;
		if (data.current_state && column.fieldname === "serial_number") {
			text = `<b>${text}</b>`;
		}
		if (data.tone === "tone-warning") {
			text = `<span class="tone-warning" style="background:#fff3cd" title="${data.note || ""}">${text}</span>`;
		}
		return text;
	},
};
