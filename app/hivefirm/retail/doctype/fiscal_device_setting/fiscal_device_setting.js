// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Fiscal Device Setting (ROZ-024): commands "Check Connection" and "X-Report"; the logic is server-side.
const FDS = "hivefirm.retail.doctype.fiscal_device_setting.fiscal_device_setting";

frappe.ui.form.on("Fiscal Device Setting", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.deletion_mark) return;
		frm.add_custom_button(__("Check Connection"), () => {
			frappe.call({
				method: `${FDS}.check_connection`,
				args: { name: frm.doc.name },
				freeze: true,
				callback: (r) => {
					const res = r.message || {};
					frappe.show_alert({ message: res.ok ? __("Connection established") : res.message, indicator: res.ok ? "green" : "red" });
					frm.reload_doc();
				},
			});
		});
		frm.add_custom_button(__("X-Report"), () => {
			frappe.call({
				method: `${FDS}.x_report`,
				args: { name: frm.doc.name },
				freeze: true,
				callback: (r) => {
					const rows = Object.entries(r.message || {}).map(([k, v]) => `<tr><td>${frappe.utils.escape_html(k)}</td><td>${frappe.utils.escape_html(String(v))}</td></tr>`);
					frappe.msgprint({ title: __("X-Report"), message: `<table class="table table-bordered">${rows.join("")}</table>` });
				},
			});
		});
	},
});
