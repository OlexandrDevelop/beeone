// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-119: commands «Заповнити за боргом» and «Підбір документів розрахунків» — only for the kinds with the table.
const CASH_RECEIPT_TABLE_KINDS = ["customer_payment", "supplier_refund"];
const CASH_RECEIPT_API = "hivefirm.money.doctype.cash_receipt.cash_receipt_form.";

frappe.ui.form.on("Cash Receipt", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0 || !CASH_RECEIPT_TABLE_KINDS.includes(frm.doc.operation_kind)) {
			return;
		}
		frm.add_custom_button(__("Заповнити за боргом"), () => hivefirm_cash_receipt_fill_by_debt(frm), __("Команди"));
		frm.add_custom_button(__("Підбір документів розрахунків"), () => hivefirm_cash_receipt_pick(frm), __("Команди"));
	},
	operation_kind(frm) {
		frm.trigger("refresh");
	},
});

function hivefirm_cash_receipt_apply(frm, doc) {
	Object.assign(frm.doc, doc);
	frm.refresh_fields();
	frm.dirty();
}

function hivefirm_cash_receipt_fill_by_debt(frm) {
	const run = (confirmed) =>
		frappe.call({
			method: CASH_RECEIPT_API + "fill_by_debt",
			args: { doc: frm.doc, confirmed: confirmed },
			callback: (r) => r.message && hivefirm_cash_receipt_apply(frm, r.message),
		});
	if ((frm.doc.payment_details || []).length) {
		frappe.confirm(__("Розшифровка платежу буде очищена"), () => run(["clear_payment_details"]));
	} else {
		run([]);
	}
}

function hivefirm_cash_receipt_pick(frm) {
	frappe.call({
		method: CASH_RECEIPT_API + "pick_settlement_documents",
		args: { doc: frm.doc },
		callback: (r) => {
			const debts = r.message || [];
			if (!debts.length) {
				frappe.msgprint(__("Немає документів розрахунків із боргом"));
				return;
			}
			const dialog = new frappe.ui.Dialog({
				title: __("Підбір документів розрахунків"),
				fields: [
					{
						fieldname: "documents",
						fieldtype: "Table",
						cannot_add_rows: true,
						cannot_delete_rows: true,
						in_place_edit: false,
						data: debts.map((d) => ({ ...d, __checked: 0 })),
						get_data: () => debts,
						fields: [
							{ fieldname: "settlement_document", fieldtype: "Data", label: __("Документ розрахунків"), in_list_view: 1, read_only: 1 },
							{ fieldname: "date", fieldtype: "Date", label: __("Дата"), in_list_view: 1, read_only: 1 },
							{ fieldname: "debt", fieldtype: "Currency", label: __("Борг"), in_list_view: 1, read_only: 1 },
						],
					},
				],
				primary_action_label: __("Додати"),
				primary_action: () => {
					const selected = dialog.fields_dict.documents.grid.get_selected_children().map((d) => d.settlement_document);
					if (!selected.length) {
						return;
					}
					dialog.hide();
					frappe.call({
						method: CASH_RECEIPT_API + "pick_settlement_documents",
						args: { doc: frm.doc, selected: selected },
						callback: (res) => res.message && hivefirm_cash_receipt_apply(frm, res.message),
					});
				},
			});
			dialog.show();
		},
	});
}
