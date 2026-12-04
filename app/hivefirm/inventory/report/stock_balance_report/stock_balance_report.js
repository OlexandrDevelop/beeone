const SBR_METHOD = "hivefirm.inventory.report.stock_balance_report.stock_balance_report";

frappe.query_reports["Stock Balance Report"] = {
	filters: [
		{ fieldname: "variant", label: __("Report Variant"), fieldtype: "Select",
			options: ["", "Залишки на дату", "Відомість за період", "Вартість запасів", "Від'ємні залишки", "Залишки з резервом"].join("\n"),
			default: "Відомість за період" },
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
	// negative values are red, the cost mark «⚠ без вартості»; turnover, reserve and balance cells drill down
	formatter(value, row, column, data, default_formatter) {
		let text = default_formatter(value, row, column, data);
		if (!data) return text;
		if (data.tones && data.tones[column.fieldname] === "negative") text = `<span class="text-danger tone-negative">${text}</span>`;
		if (column.fieldname === "group" && data.cost_mark) text += ` <span class="text-warning">${data.cost_mark}</span>`;
		const target = data.drill_targets && data.drill_targets[column.fieldname];
		// resources «one under another»: the cell is [quantity, cost], the quantity decides
		const raw = data[column.fieldname];
		if (target && flt(Array.isArray(raw) ? raw[0] : raw)) {
			text = `<a class="sbr-drill" data-field="${column.fieldname}" data-row="${encodeURIComponent(JSON.stringify(data))}">${text}</a>`;
		}
		return text;
	},
	onload(report) {
		report.page.wrapper.on("click", ".sbr-drill", function () {
			const data = JSON.parse(decodeURIComponent($(this).attr("data-row")));
			const target = data.drill_targets[$(this).attr("data-field")];
			const first = (v) => (v ? String(v).split(",")[0] : undefined);
			if (target.report) {
				const filters = { date: data.drill_date_to, warehouse: data.drill_warehouse, item: data.drill_item };
				if (target.report === "Stock Reservations Report") filters.organization = first(data.drill_organization);
				else Object.assign(filters, { show_bins: 1, category: data.drill_category, batch: data.drill_batch });
				Object.keys(filters).forEach((k) => filters[k] === undefined && delete filters[k]);
				frappe.set_route("query-report", target.report, filters);
				return;
			}
			// «Прихід»/«Видаток» → the registrar documents of the period with the position selection
			frappe.call({
				method: `${SBR_METHOD}.get_registrars`,
				args: { kind: target.kind, date_from: data.drill_date_from, date_to: data.drill_date_to, warehouse: data.drill_warehouse,
					item: data.drill_item, item_variant: data.drill_item_variant, batch: data.drill_batch,
					organization: data.drill_organization, category: data.drill_category },
			}).then((r) => {
				const rows = (r.message || []).map((m) =>
					`<tr><td>${m.posting_date}</td><td><a href="/app/${frappe.router.slug(m.registrar_type)}/${m.registrar}">${__(m.registrar_type)} ${m.registrar}</a></td><td>${m.item}</td><td>${m.qty}</td><td>${m.amount}</td></tr>`
				).join("");
				frappe.msgprint({ title: target.kind === "receipt" ? __("Receipt") : __("Expense"),
					message: `<table class="table table-bordered"><tr><th>${__("Date")}</th><th>${__("Registrar")}</th><th>${__("Item")}</th><th>${__("Quantity")}</th><th>${__("Amount")}</th></tr>${rows}</table>` });
			});
		});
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
