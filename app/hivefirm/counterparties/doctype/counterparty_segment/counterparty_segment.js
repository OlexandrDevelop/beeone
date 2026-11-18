// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.ui.form.on("Counterparty Segment", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.segment_kind !== "dynamic" || !frm.perm[0] || !frm.perm[0].write) {
			return;
		}
		frm.add_custom_button(__("Оновити склад"), () => {
			frappe.call({
				method: "hivefirm.counterparties.api.refresh_segment_api",
				args: { segment: frm.doc.name },
				freeze: true,
				callback() {
					frm.reload_doc();
				},
			});
		});
	},
});
