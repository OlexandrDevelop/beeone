// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Cash Box form (KOM-085): command «Залишки і обороти» opens the report with a filter on the cash box.
var CASH_BOX = "beeone_app.company.doctype.cash_box.cash_box";

frappe.ui.form.on("Cash Box", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Balances and Turnovers"), () => {
			frappe.call({
				method: `${CASH_BOX}.get_report_filters`,
				args: { cash_box: frm.doc.name },
				callback(r) {
					frappe.route_options = r.message;
					frappe.set_route("query-report", "Cash Balance Report");
				},
			});
		});
	},
});
