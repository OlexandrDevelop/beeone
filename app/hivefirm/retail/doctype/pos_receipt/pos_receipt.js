// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// POS Receipt (ROZ-070, ROZ-090): header behaviour is server-side (pos_receipt_form.py, driven by hivefirm_forms.js).
// Client: the fields filled by the program are read-only; the commands by status (the machine is in retail/platform.py).
const POS_RECEIPT_READONLY = [
	"posting_date", "posting_time", "receipt_uid", "organization", "store", "warehouse", "shift", "cashier",
	"receipt_status", "currency", "business_line", "acquiring_contract", "fiscal_code", "fiscal_datetime",
	"fiscal_qr", "fiscal_mode", "provider_message", "retail_report",
];
const RECEIPT_COMMANDS = {
	draft: ["Fiscalize", "Cancel Receipt"],
	awaiting_payment: ["Fiscalize", "Cancel Receipt"],
	offline_pending: [],
	fiscal_error: ["Retry"],
	fiscalized: ["Return", "Print"],
	cancelled: [],
	returned: [],
};
const RECEIPT_STATUS_COMMAND = "hivefirm.retail.receipt_states.run_command";

frappe.ui.form.on("POS Receipt", {
	refresh(frm) {
		POS_RECEIPT_READONLY.forEach((field) => frm.set_df_property(field, "read_only", 1));
		if (frm.is_new()) return;
		(RECEIPT_COMMANDS[frm.doc.receipt_status] || []).forEach((command) => {
			frm.add_custom_button(__(command), () => run_receipt_command(frm, command), __("Commands"));
		});
	},
});

function run_receipt_command(frm, command) {
	if (command === "Print") return frm.print_doc();
	if (command === "Return") {
		return frappe.new_doc("POS Return", { receipt: frm.doc.name });
	}
	frappe.call({
		method: RECEIPT_STATUS_COMMAND,
		args: { receipt: frm.doc.name, command },
		freeze: true,
		callback: () => frm.reload_doc(),
	});
}
