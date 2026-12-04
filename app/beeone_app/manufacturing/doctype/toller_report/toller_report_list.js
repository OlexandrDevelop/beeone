// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Toller Report list (VYR-022): columns date, number, customer, processing fee (docs/виробництво/звіт-давальцю.md,
// «Форми»); statuses Draft → Submitted → Cancelled.
frappe.listview_settings["Toller Report"] = {
	add_fields: ["posting_date", "posting_time", "counterparty", "processing_fee", "docstatus"],
	order_by: "posting_date desc, posting_time desc, name desc",
	hide_name_column: false,

	get_indicator(doc) {
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		if (doc.docstatus === 1) return [__("Submitted"), "green", "docstatus,=,1"];
		return [__("Draft"), "orange", "docstatus,=,0"];
	},
};

// Document form (header, tables): command «Заповнити залишками сировини замовника» of the table «Витрачена сировина»
frappe.ui.form.on("Toller Report", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.fields_dict.materials_used.grid.add_custom_button(__("Fill with the customer's raw material balances"), () => {
			if (!frm.doc.organization || !frm.doc.counterparty) {
				frappe.msgprint(__("Fill in the organization and the customer first"));
				return;
			}
			frappe.call({
				method: "beeone_app.manufacturing.doctype.toller_report.toller_report_form.fill_customer_materials",
				args: { doc: frm.doc },
				callback(r) {
					if (!r.message) return;
					frm.set_value("materials_used", r.message.materials_used || []);
					frm.refresh_field("materials_used");
				},
			});
		});
	},
});
