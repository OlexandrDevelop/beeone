// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

frappe.ui.form.on("Delivery Service Setting", {
	refresh(frm) {
		if (frm.is_new()) return;
		const API = "beeone_app.sales.doctype.delivery_service_setting.delivery_service_setting.";
		frm.add_custom_button(__("Підключити"), () => frappe.call({ method: API + "connect", args: { name: frm.doc.name }, freeze: true }).then((r) => {
			frappe.show_alert({ message: r.message.message, indicator: r.message.ok ? "green" : "red" });
			frm.reload_doc();
		}), __("Дії"));
		frm.add_custom_button(__("Оновити довідники"), () => frappe.call({ method: API + "refresh_directories", args: { name: frm.doc.name }, freeze: true }).then(() => frm.reload_doc()), __("Дії"));
		frm.set_query("sender_warehouse", () => ({ filters: { city: frm.doc.sender_city, is_active: 1, warehouse_kind: ["!=", "postomat"] } }));
	},
	sender_city(frm) { frm.set_value("sender_warehouse", null); },
});
