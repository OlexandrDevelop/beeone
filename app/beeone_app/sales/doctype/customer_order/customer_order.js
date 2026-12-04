// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// docs/продажі/замовлення-покупця.md, «Форми»: persistent header,
// goods/payment/additional tabs; retain every table and its existing handlers.
beeone.form.LAYOUTS["Customer Order"] = {
	kind: "document",
	head: ["counterparty"],
	header_fields: ["posting_date", "posting_time", "operation_kind", "counterparty", "contract", "order_state"],
	groups: [
		{ key: "goods", label: "Goods and Services", fields: [], tables: ["inventory", "auto_discount_detail", "works", "materials", "performers"] },
		{ key: "payment", label: "Payment", fields: ["use_payment_calendar"], tables: ["payment_calendar"] },
		{ key: "more", label: "Additional", fields: ["organization", "reserve_warehouse", "department", "bank_account", "contact_person", "responsible", "shipment_date", "shipment_time", "payment_kind", "warehouse_comment", "approved_by_manager", "discount_type", "discount_card", "work_start", "work_end", "work_object", "default_performer"] },
	],
	tables: [],
	totals: [["document_amount", "Document Amount", true], ["vat_amount", "Vat Amount"], ["discount_amount", "Discount Amount"]],
};

// Customer Order form: the column «Резерв» of the table «Запаси» is shown while «Резервування запасів» is on (PRD-01-2).
// The column is drawn by default; it is taken off once, when the option is known to be off.
frappe.ui.form.on("Customer Order", {
	setup(frm) {
		frappe.xcall("beeone_app.sales.doctype.customer_order.customer_order.reservation_enabled").then((on) => {
			const grid = frm.fields_dict.inventory && frm.fields_dict.inventory.grid;
			if (!on && grid && grid.get_docfield("reserve")) grid.update_docfield_property("reserve", "hidden", 1);
		});
	},
	refresh(frm) {
		if (window.beeone_app?.options?.apply) {
			beeone_app.options.apply(frm);
		}
		// «Заповнити резерв» over «Запаси» (замовлення-покупця.md «Форми»), T-2549
		const grid = frm.fields_dict.inventory && frm.fields_dict.inventory.grid;
		if (!grid) return;
		const label = __("Заповнити резерв");
		if (frm.doc.docstatus !== 0) {
			grid.custom_buttons[label] && grid.custom_buttons[label].addClass("hidden");
			return;
		}
		if (!grid.custom_buttons[label]) {
			grid.add_custom_button(label, () =>
				frappe
					.xcall("beeone_app.sales.doctype.customer_order.customer_order_materials_form.fill_reserve_command", { doc: frm.doc })
					.then((doc) => {
						frappe.model.sync(doc);
						frm.refresh_fields();
						frm.dirty();
					})
			);
		} else grid.custom_buttons[label].removeClass("hidden");
	},
});
