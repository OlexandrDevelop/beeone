// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// T-2795: the test lead of the emulator goes through the same signed webhook as a real lead of Meta.
frappe.ui.form.on("Meta Lead Ads Settings", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.mode !== "emulator") {
			return;
		}
		frm.add_custom_button(__("Send Test Lead"), () => {
			frappe.call({
				method: "beeone_app.crm.doctype.meta_lead_ads_settings.meta_lead_ads_settings.send_test_lead",
				args: { name: frm.doc.name },
				callback: (r) => {
					const first = ((r.message || {}).results || [])[0] || {};
					frappe.msgprint(first.lead ? __("Lead {0}: {1}", [first.lead, first.result]) : __("Not taken: {0}", [first.reason || first.result || ""]));
				},
			});
		});
	},
});
