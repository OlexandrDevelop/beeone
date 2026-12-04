// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.ui.form.on("Counterparty Access Group", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		frm.add_custom_button(__("Counterparties of Group"), () => {
			frappe.call({
				method: "beeone_app.counterparties.api.counterparties_of_group",
				args: { access_group: frm.doc.name },
				callback(r) {
					frappe.route_options = r.message;
					frappe.set_route("List", "Counterparty");
				},
			});
		});
	},
});
