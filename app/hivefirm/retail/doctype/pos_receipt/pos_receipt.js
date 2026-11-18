// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// POS Receipt (ROZ-070): header behaviour is server-side (pos_receipt_form.py, driven by hivefirm_forms.js).
// Client only: the fields filled by the program are read-only.
const POS_RECEIPT_READONLY = [
	"posting_date", "posting_time", "receipt_uid", "organization", "store", "warehouse", "shift", "cashier",
	"receipt_status", "currency", "business_line", "acquiring_contract", "fiscal_code", "fiscal_datetime",
	"fiscal_qr", "fiscal_mode", "provider_message", "retail_report",
];

frappe.ui.form.on("POS Receipt", {
	refresh(frm) {
		POS_RECEIPT_READONLY.forEach((field) => frm.set_df_property(field, "read_only", 1));
	},
});
