// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Campaign Mailing commands (docs/crm/розсилка.md): server side is beeone_app.crm.mailing_service
const MAILING_SERVICE = "beeone_app.crm.mailing_service";

function run_mailing_command(frm, method) {
	frappe.call({
		method: `${MAILING_SERVICE}.${method}`,
		args: { mailing: frm.doc.name },
		freeze: true,
		callback: () => frm.reload_doc(),
		error: () => frm.reload_doc(),
	});
}

frappe.ui.form.on("Campaign Mailing", {
	refresh(frm) {
		if (frm.is_new() || frm.is_dirty()) return;
		const state = frm.doc.state;
		if (state === "draft") {
			frm.add_custom_button(__("Сформувати"), () => run_mailing_command(frm, "build"));
			frm.add_custom_button(__("Запланувати"), () => run_mailing_command(frm, "schedule"));
		}
		if (state === "draft" || state === "scheduled") {
			frm.add_custom_button(__("Надіслати"), () => run_mailing_command(frm, "send"));
		}
		if (["draft", "scheduled", "sending"].includes(state)) {
			frm.add_custom_button(__("Скасувати"), () => run_mailing_command(frm, "cancel"));
		}
	},
});
