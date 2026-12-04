// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Packaging Return list (VZR-038): columns date, number, kind, counterparty, amount (docs/взаєморозрахунки/повернення-тари.md,
// «Форми»); statuses Draft → Submitted → Cancelled.
frappe.listview_settings["Packaging Return"] = {
	add_fields: ["posting_date", "posting_time", "operation_kind", "counterparty", "total_amount", "docstatus"],
	order_by: "posting_date desc, posting_time desc, name desc",
	hide_name_column: false,

	get_indicator(doc) {
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		if (doc.docstatus === 1) return [__("Submitted"), "green", "docstatus,=,1"];
		return [__("Draft"), "orange", "docstatus,=,0"];
	},
};

// Document form: command «Заповнити залишками» of the table «Тара»
frappe.ui.form.on("Packaging Return", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.fields_dict.packaging.grid.add_custom_button(__("Fill with balances"), () => {
			if (!frm.doc.counterparty) {
				frappe.msgprint(__("Fill in the counterparty first"));
				return;
			}
			frappe.call({
				method: "beeone_app.settlements.doctype.packaging_return.packaging_return_form.fill_balances",
				args: { doc: frm.doc },
				callback(r) {
					if (!r.message) return;
					frm.set_value("packaging", r.message.packaging || []);
					frm.set_value("total_amount", r.message.total_amount || 0);
					frm.refresh_field("packaging");
				},
			});
		});
	},
});
