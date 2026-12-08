// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// docs/продажі/замовлення-покупця.md, «Форми»: persistent header,
// goods/payment/additional tabs; retain every table and its existing handlers.
beeone.form.LAYOUTS["Customer Order"] = {
	kind: "document",
	head: ["counterparty"],
	header_fields: ["posting_date", "posting_time", "operation_kind", "counterparty", "contract"],
	groups: [
		{ key: "goods", label: "Goods and Services", fields: [], tables: ["inventory", "services", "auto_discount_detail", "works", "materials", "performers"] },
		{ key: "payment", label: "Payment", fields: ["use_payment_calendar"], tables: ["payment_calendar"] },
		{ key: "more", label: "Additional", fields: ["organization", "reserve_warehouse", "department", "bank_account", "contact_person", "responsible", "shipment_date", "shipment_time", "payment_kind", "warehouse_comment", "approved_by_manager", "discount_type", "discount_card", "work_start", "work_end", "work_object", "default_performer"] },
	],
	// T-2755: the order of sale keeps the goods and the services in two tables, as 1С («Товари (N)», «Послуги (N)»;
	// the number of rows is the counter of the tab)
	tables: [
		{ field: "inventory", label: "Goods" },
		{ field: "services", label: "Services" },
	],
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
		const services = frm.fields_dict.services && frm.fields_dict.services.grid;
		if (services && !services.bo_service_columns) {
			// «Послуги» (T-2755) are rows of the same DocType as «Товари»: the columns of this grid only (grid-local
			// docfield copies, «Товари» keep theirs) — no reserve and no batch, the content of the service is shown
			services.bo_service_columns = true;
			const apply = services._apply_column_disp_overrides;
			services._apply_column_disp_overrides = function () {
				apply.call(this);
				this.docfields = this.docfields.map((df) => (df.fieldname === "content" ? Object.assign({}, df, { in_list_view: 1 }) : df));
			};
			services.set_column_disp_in_list_view(["reserve", "batch"], false);
		}
		// «Підбір» over «Послуги» as over «Товари»: the picker puts each item into its own table (inventory/picker.py);
		// a posted order is edited in place, so the picker is there too (T-2778)
		if (services && beeone_app.picker) {
			const pick = __("Підбір");
			if (!beeone_app.picker.editable(frm)) services.custom_buttons[pick] && services.custom_buttons[pick].addClass("hidden");
			else if (!services.custom_buttons[pick]) services.add_custom_button(pick, () => beeone_app.picker.open(frm));
			else services.custom_buttons[pick].removeClass("hidden");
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
