const SRR_METHOD = "beeone_app.inventory.report.stock_reservations_report.stock_reservations_report";

frappe.query_reports["Stock Reservations Report"] = {
	filters: [
		{ fieldname: "variant", label: __("Report Variant"), fieldtype: "Select",
			options: ["", "За замовленнями", "За номенклатурою", "Нестача резерву"], default: "За номенклатурою" },
		{ fieldname: "date", label: __("Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
		{ fieldname: "warehouse", label: __("Warehouse"), fieldtype: "MultiSelectList", options: "Business Unit",
			get_data: (txt) => frappe.db.get_link_options("Business Unit", txt, { unit_type: ["in", ["warehouse", "retail_store"]], is_group: 0 }) },
		{ fieldname: "customer_order", label: __("Customer Order"), fieldtype: "MultiSelectList", options: "Customer Order",
			// only orders in the open states (not the groups «Завершене» / «Скасоване»)
			get_data: (txt) => frappe.call({
				method: "beeone_app.inventory.report.stock_reservations_report.stock_reservations_report.get_open_orders",
				args: { txt },
			}).then((r) => r.message || []) },
		{ fieldname: "counterparty", label: __("Counterparty"), fieldtype: "Link", options: "Counterparty" },
		{ fieldname: "item", label: __("Item"), fieldtype: "MultiSelectList", options: "Item",
			get_data: (txt) => frappe.db.get_link_options("Item", txt) },
		{ fieldname: "responsible", label: __("Responsible"), fieldtype: "Link", options: "Employee" },
		{ fieldname: "only_shortage", label: __("Only Shortage"), fieldtype: "Check", default: 0 },
	],
	// shortage is red; a reserve above the demand is yellow with the mark (docs "Оформлення")
	formatter(value, row, column, data, default_formatter) {
		let text = default_formatter(value, row, column, data);
		if (!data) return text;
		if (column.fieldname === "shortage_qty" && flt(data.shortage_qty) > 0) {
			text = `<span class="text-danger">${text}</span>`;
		}
		if (column.fieldname === "reserved_qty" && data.drill_customer_order) {
			text = `<a class="srr-drill-reserved" data-row="${encodeURIComponent(JSON.stringify(data))}">${text}</a>`;
		}
		if (column.fieldname === "free_qty" && flt(data.free_qty)) {
			text = `<a class="srr-drill-free" data-row="${encodeURIComponent(JSON.stringify(data))}">${text}</a>`;
		}
		if (data.tone === "tone-warning") {
			text = `<span class="tone-warning" style="background:#fff3cd">${text}</span>`;
		}
		return text;
	},
	onload(report) {
		const wrapper = report.page.wrapper;
		// reserved → the movements of the reserve (registrar documents)
		wrapper.on("click", ".srr-drill-reserved", function () {
			const data = JSON.parse(decodeURIComponent($(this).attr("data-row")));
			frappe.call({
				method: `${SRR_METHOD}.get_reservation_movements`,
				args: {
					customer_order: data.drill_customer_order,
					item: data.drill_item,
					warehouse: data.drill_warehouse,
					item_variant: data.drill_item_variant,
					date: data.drill_date,
					organization: data.drill_organization,
				},
			}).then((r) => {
				const rows = (r.message || []).map((m) =>
					`<tr><td>${m.posting_date}</td><td><a href="/app/${frappe.router.slug(m.registrar_type)}/${m.registrar}">${m.registrar_type} ${m.registrar}</a></td><td>${m.qty}</td></tr>`
				).join("");
				frappe.msgprint({ title: __("Reserved"), message: `<table class="table table-bordered"><tr><th>${__("Date")}</th><th>${__("Registrar")}</th><th>${__("Quantity")}</th></tr>${rows}</table>` });
			});
		});
		// free balance → Stock Balance Report with the filters
		wrapper.on("click", ".srr-drill-free", function () {
			const data = JSON.parse(decodeURIComponent($(this).attr("data-row")));
			const options = { date_to: data.drill_date };
			if (data.drill_item) options.item = data.drill_item;
			if (data.drill_warehouse) options.warehouse = data.drill_warehouse;
			if (data.drill_organization) options.organization = data.drill_organization;
			frappe.set_route("query-report", "Stock Balance Report", options);
		});
	},
};
