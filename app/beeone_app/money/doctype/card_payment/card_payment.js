// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-225: the command «Заповнити за рахунком» — the server adds a row of the chosen invoice for payment with a remainder.
frappe.ui.form.on("Card Payment", {
	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Заповнити за рахунком"), () => frm.trigger("fill_by_invoice"));
		}
	},
	fill_by_invoice(frm) {
		const filters = { docstatus: 1 };
		if (frm.doc.organization) filters.organization = frm.doc.organization;
		if (frm.doc.counterparty) filters.counterparty = frm.doc.counterparty;
		frappe.prompt(
			{
				fieldname: "invoice",
				fieldtype: "Link",
				options: "Sales Invoice for Payment",
				label: __("Рахунок на оплату"),
				reqd: 1,
				get_query: () => ({ filters }),
			},
			async (values) => {
				const r = await frappe.call({
					method: "beeone_app.money.doctype.card_payment.card_payment_basis.fill_by_invoice",
					args: { doc: frm.doc, invoice: values.invoice },
				});
				if (!r.message) return;
				frm.clear_table("payment_details");
				for (const row of r.message.payment_details || []) {
					frm.add_child("payment_details", row);
				}
				if (!frm.doc.counterparty) frm.set_value("counterparty", r.message.counterparty);
				frm.set_value("document_amount", r.message.document_amount);
				frm.set_value("total_vat", r.message.total_vat);
				frm.refresh_field("payment_details");
			},
			__("Заповнити за рахунком"),
		);
	},
});
