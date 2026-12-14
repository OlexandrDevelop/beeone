// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

frappe.query_reports["Delivery Cash On Delivery Report"] = {
	filters: [
		{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
		{ fieldname: "provider", label: __("Delivery Provider"), fieldtype: "Link", options: "Delivery Provider" },
		{ fieldname: "date_from", label: __("Period From"), fieldtype: "Date", default: frappe.datetime.month_start() },
		{ fieldname: "date_to", label: __("Period To"), fieldtype: "Date", default: frappe.datetime.month_end() },
		{ fieldname: "transfer_state", label: __("Transfer State"), fieldtype: "Select", options: "all\nexpected\ndebt\noverdue\nclosed", default: "all" },
		{ fieldname: "counterparty", label: __("Counterparty"), fieldtype: "Link", options: "Counterparty" },
		{ fieldname: "variant", label: __("Variant"), fieldtype: "Select", options: "cod\ndebt\noverdue_transfers\nact_shipments", default: "cod" },
	],
	onload(report) {
		// «Створити надходження послуг»: a draft «Прибуткова накладна» for the waybills of the variant «Відправлення для акта НП»
		report.page.add_inner_button(__("Створити надходження послуг"), () => {
			const values = report.get_values();
			const names = (report.data || []).map((row) => row.waybill).filter(Boolean);
			if (!names.length) return frappe.msgprint(__("Немає ЕН для акта"));
			frappe.call({
				method: "beeone_app.sales.report.delivery_cash_on_delivery_report.delivery_cash_on_delivery_report.create_purchase_receipt_draft",
				args: { organization: values.organization, provider: values.provider || "nova_poshta", waybills: names },
				freeze: true,
			}).then((r) => frappe.set_route("Form", "Purchase Receipt", r.message.document));
		});
	},
	formatter(value, row, column, data, default_formatter) {
		const html = default_formatter(value, row, column, data);
		return data && data.overdue_days > 0 && ["debt", "overdue_days"].includes(column.fieldname) ? `<span style="color:red">${html}</span>` : html;
	},
};
