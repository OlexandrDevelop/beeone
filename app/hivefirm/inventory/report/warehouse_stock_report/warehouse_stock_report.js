const WSR_METHOD = "hivefirm.inventory.report.warehouse_stock_report.warehouse_stock_report";
frappe.query_reports["Warehouse Stock Report"] = {
	filters: [
		{ fieldname: "variant", label: __("Report Variant"), fieldtype: "Select",
			options: ["", "За складами", "За комірками", "Де лежить товар", "Очікуване"], default: "За комірками" },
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
	// negative balances are red (docs "Оформлення"); the balance and the pending columns drill down
	formatter(value, row, column, data, default_formatter) {
		let text = default_formatter(value, row, column, data);
		if (!data) return text;
		if (["qty", "pending_receipt", "pending_issue", "expected_qty"].includes(column.fieldname) && flt(data[column.fieldname]) < 0) {
			text = `<span class="text-danger">${text}</span>`;
		}
		const kinds = { qty: "qty", pending_receipt: "receipt", pending_issue: "issue" };
		if (kinds[column.fieldname] && flt(data[column.fieldname])) {
			text = `<a class="wsr-drill" data-kind="${kinds[column.fieldname]}" data-row="${encodeURIComponent(JSON.stringify(data))}">${text}</a>`;
		}
		return text;
	},
	onload(report) {
		const wrapper = report.page.wrapper;
		const params = (data) => ({
			warehouse: data.drill_warehouse, item: data.drill_item, item_variant: data.drill_item_variant,
			batch: data.drill_batch, date: data.drill_date, organization: data.drill_organization,
		});
		wrapper.on("click", ".wsr-drill", function () {
			const kind = $(this).attr("data-kind");
			const data = JSON.parse(decodeURIComponent($(this).attr("data-row")));
			if (kind === "qty") {
				// balance → the turnovers of the position in the bin (registrar documents)
				frappe.call({ method: `${WSR_METHOD}.get_turnovers`, args: { ...params(data), bin: data.drill_bin } }).then((r) => {
					const rows = (r.message || []).map((m) =>
						`<tr><td>${m.posting_date}</td><td><a href="/app/${frappe.router.slug(m.registrar_type)}/${m.registrar}">${__(m.registrar_type)} ${m.registrar}</a></td><td>${m.bin || ""}</td><td>${m.direction === "expense" ? "-" : ""}${m.qty}</td></tr>`
					).join("");
					frappe.msgprint({ title: __("Balance"), message: `<table class="table table-bordered"><tr><th>${__("Date")}</th><th>${__("Registrar")}</th><th>${__("Storage Bin")}</th><th>${__("Quantity")}</th></tr>${rows}</table>` });
				});
				return;
			}
			// pending → the basis documents; a click opens the basis, the action creates the order on it
			frappe.call({
				method: `${WSR_METHOD}.get_pending_basis`,
				args: { kind, ...params(data), basis_document_type: data.drill_basis_document_type, basis_document: data.drill_basis_document },
			}).then((r) => {
				const rows = (r.message || []);
				const body = rows.map((m, i) =>
					`<tr><td><a href="/app/${frappe.router.slug(m.basis_document_type)}/${m.basis_document}">${__(m.basis_document_type)} ${m.basis_document}</a></td><td>${m.qty}</td>` +
					`<td><button class="btn btn-xs btn-default wsr-create-order" data-i="${i}">${kind === "receipt" ? __("Create Warehouse Receipt Order") : __("Create Warehouse Issue Order")}</button></td></tr>`
				).join("");
				const dialog = frappe.msgprint({ title: kind === "receipt" ? __("To Receive") : __("To Ship"),
					message: `<table class="table table-bordered"><tr><th>${__("Basis Document")}</th><th>${__("Quantity")}</th><th></th></tr>${body}</table>` });
				$(dialog.$wrapper).on("click", ".wsr-create-order", function () {
					const m = rows[$(this).attr("data-i")];
					frappe.new_doc(m.order_doctype, { warehouse: m.warehouse, basis_doctype: m.basis_document_type, basis_document: m.basis_document });
				});
			});
		});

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
