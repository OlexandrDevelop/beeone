// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// T-2795: the code of the form is computed by the server on load (Lead Capture Form.onload); the key is renewed on the server.
frappe.ui.form.on("Lead Capture Form", {
	refresh(frm) {
		if (frm.is_new()) {
			return;
		}
		frm.add_custom_button(__("New Key"), () => {
			frappe.confirm(__("The old code stops working at once. Continue?"), () => {
				frappe.call({
					method: "beeone_app.crm.doctype.lead_capture_form.lead_capture_form.regenerate_token",
					args: { name: frm.doc.name },
					callback: () => frm.reload_doc(),
				});
			});
		});
		frm.add_custom_button(__("Intake Log"), () =>
			frappe.set_route("List", "Lead Capture Log", { form: frm.doc.name })
		);
	},
});
