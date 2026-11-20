// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Customer Order form: the column «Резерв» of the table «Запаси» is shown while «Резервування запасів» is on (PRD-01-2).
// The column is drawn by default; it is taken off once, when the option is known to be off.
frappe.ui.form.on("Customer Order", {
	setup(frm) {
		frappe.xcall("hivefirm.sales.doctype.customer_order.customer_order.reservation_enabled").then((on) => {
			const grid = frm.fields_dict.inventory && frm.fields_dict.inventory.grid;
			if (!on && grid && grid.get_docfield("reserve")) grid.update_docfield_property("reserve", "hidden", 1);
		});
	},
});
