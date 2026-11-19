// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-136: form commands «Заповнити за заявкою», «Провести», «Друк».
const CASH_PAYMENT_TABLE_KINDS = ["supplier_payment", "customer_refund"];

frappe.ui.form.on("Cash Payment", {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && CASH_PAYMENT_TABLE_KINDS.includes(frm.doc.operation_kind)) {
			frm.add_custom_button(__("Заповнити за заявкою"), () => hivefirm_cash_payment_fill_from_request(frm), __("Команди"));
		}
		if (!frm.is_new() && frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Провести"), () => frm.savesubmit(), __("Команди"));
		}
		if (!frm.is_new()) {
			frm.add_custom_button(__("Друк"), () => frm.print_doc(), __("Команди"));
		}
	},
	operation_kind(frm) {
		frm.trigger("refresh");
	},
});

function hivefirm_cash_payment_fill_from_request(frm) {
	frappe.call({
		method: "hivefirm.money.list.fill_from_payment_request",
		args: { doc: frm.doc },
		callback: (r) => {
			if (!r.message) {
				return;
			}
			Object.assign(frm.doc, r.message);
			frm.refresh_fields();
			frm.dirty();
		},
	});
}
