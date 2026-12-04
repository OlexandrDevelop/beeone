// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Processor Report list (VYR-023): columns date, number, processor, processing fee (docs/виробництво/звіт-переробника.md,
// «Форми»); statuses Draft → Submitted → Cancelled.
frappe.listview_settings["Processor Report"] = {
	add_fields: ["posting_date", "posting_time", "counterparty", "processing_fee", "docstatus"],
	order_by: "posting_date desc, posting_time desc, name desc",
	hide_name_column: false,

	get_indicator(doc) {
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		if (doc.docstatus === 1) return [__("Submitted"), "green", "docstatus,=,1"];
		return [__("Draft"), "orange", "docstatus,=,0"];
	},
};

// Document form (header, tables «Продукція», «Витрачена сировина»): command «Заповнити залишками у переробника»
frappe.ui.form.on("Processor Report", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.fields_dict.materials_used.grid.add_custom_button(__("Fill with the balances at the processor"), () => {
			if (!frm.doc.organization || !frm.doc.processor_warehouse) {
				frappe.msgprint(__("Fill in the organization and the processor's warehouse first"));
				return;
			}
			frappe.call({
				method: "beeone_app.manufacturing.doctype.processor_report.processor_report_form.fill_processor_materials",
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
