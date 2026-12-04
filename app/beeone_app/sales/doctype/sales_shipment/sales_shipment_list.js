// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Sales Shipment list (PRD-076): indicator by the document status («Не проведено», «Проведено», «Скасовано»), the
// payment status column calculated by the server for the page in one call, quick filters counterparty, warehouse,
// operation kind and «Лише мої». The payment status is never stored.
frappe.provide("beeone_app.sales");

beeone_app.sales.SHIPMENT_LIST = "beeone_app.sales.doctype.sales_shipment.sales_shipment_list";
beeone_app.sales.shipment_payment = beeone_app.sales.shipment_payment || {};

frappe.listview_settings["Sales Shipment"] = {
	add_fields: [
		"posting_date", "counterparty", "operation_kind", "warehouse", "document_amount", "currency", "responsible",
		"customer_order", "docstatus",
	],
	// newest first: by date, then by time
	order_by: "posting_date desc, posting_time desc",

	get_indicator(doc) {
		const status = { 0: ["Не проведено", "light-gray"], 1: ["Проведено", "blue"], 2: ["Скасовано", "red"] }[doc.docstatus];
		const paid = (beeone_app.sales.shipment_payment[doc.name] || {}).payment_status;
		return [__(paid && doc.docstatus === 1 ? paid : status[0]), paid && doc.docstatus === 1 ? beeone_app.sales.shipment_payment[doc.name].color : status[1], "docstatus,=," + doc.docstatus];
	},

	// the payment statuses of the shown page are calculated by the server in one call; the page is drawn again once
	refresh(listview) {
		const names = (listview.data || []).filter((d) => d.docstatus === 1 && !(d.name in beeone_app.sales.shipment_payment)).map((d) => d.name);
		if (!names.length) return;
		frappe.call({
			method: `${beeone_app.sales.SHIPMENT_LIST}.get_payment_statuses`,
			args: { names },
			callback(r) {
				names.forEach((n) => (beeone_app.sales.shipment_payment[n] = {}));
				Object.assign(beeone_app.sales.shipment_payment, r.message || {});
				listview.render_list();
			},
		});
	},

	formatters: {
		payment_status(value, df, doc) {
			const info = beeone_app.sales.shipment_payment[doc.name] || {};
			return info.payment_status ? __(info.payment_status) : "";
		},
	},

	onload(listview) {
		["counterparty", "warehouse", "operation_kind"].forEach((fieldname) => {
			const df = frappe.meta.get_docfield("Sales Shipment", fieldname);
			listview.page.add_field({
				fieldname,
				label: __(df.label),
				fieldtype: df.fieldtype === "Select" ? "Select" : "Link",
				options: df.options,
				change() {
					const value = this.get_value();
					listview.filter_area.remove(fieldname);
					if (value) listview.filter_area.add([["Sales Shipment", fieldname, "=", value]]);
				},
			});
		});

		// «Лише мої»: the author or the responsible employee of the user
		listview.page.add_field({
			fieldname: "only_mine",
			label: __("Лише мої"),
			fieldtype: "Check",
			change() {
				listview.filter_area.remove("name");
				if (!this.get_value()) return;
				frappe.call({
					method: `${beeone_app.sales.SHIPMENT_LIST}.get_filter_names`,
					callback(r) {
						const names = r.message || [];
						listview.filter_area.add([["Sales Shipment", "name", "in", names.length ? names : ["-"]]]);
					},
				});
			},
		});
	},
};
