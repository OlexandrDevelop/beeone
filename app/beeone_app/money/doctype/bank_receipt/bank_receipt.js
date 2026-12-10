// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// GRO-140: visibility of the header fields — the organization by use_multiple_organizations,
// the rate and multiplicity by use_multi_currency and a currency other than the accounting one.
frappe.ui.form.on("Bank Receipt", {
	refresh(frm) {
		frm.trigger("toggle_header_fields");
	},
	currency(frm) {
		frm.trigger("toggle_header_fields");
	},
	bank_account(frm) {
		frm.trigger("toggle_header_fields");
	},
	async toggle_header_fields(frm) {
		const get = (name) => frappe.db.get_single_value("BeeOne Settings", name);
		const [multi_org, multi_currency, accounting_currency] = await Promise.all([
			get("use_multiple_organizations"),
			get("use_multi_currency"),
			get("accounting_currency"),
		]);
		const foreign = !!frm.doc.currency && frm.doc.currency !== accounting_currency;
		frm.toggle_display("organization", !!multi_org);
		frm.toggle_display(["exchange_rate", "exchange_multiplicity"], !!multi_currency && foreign);
		frm.set_df_property("currency", "read_only", 1);
	},
});

// GRO-145: the command «Заповнити за операціями» of the acquiring details — the server adds the open card operations.
frappe.ui.form.on("Bank Receipt", {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.operation_kind === "from_acquirer") {
			frm.add_custom_button(__("Заповнити за операціями еквайрингу"), () => frm.trigger("fill_by_card_operations"), __("Actions"));
		}
	},
	async fill_by_card_operations(frm) {
		const r = await frappe.call({
			method: "beeone_app.money.doctype.bank_receipt.bank_receipt_form.fill_by_card_operations",
			args: { doc: frm.doc },
		});
		if (!r.message) return;
		frm.clear_table("acquiring_details");
		for (const row of r.message.acquiring_details || []) {
			frm.add_child("acquiring_details", {
				card_operation: row.card_operation,
				payments_amount: row.payments_amount,
				commission_amount: row.commission_amount,
				credited_amount: row.credited_amount,
			});
		}
		frm.set_value("document_amount", r.message.document_amount);
		frm.set_value("bank_commission", r.message.bank_commission);
		frm.refresh_field("acquiring_details");
	},
});

// GRO-153: the command «Підбір рахунків на оплату» (customer_payment) — adds the rows of the invoices of the counterparty
// with a balance above zero, payment_amount = the balance.
frappe.ui.form.on("Bank Receipt", {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.operation_kind === "customer_payment") {
			frm.add_custom_button(__("Підбір рахунків на оплату"), () => frm.trigger("pick_invoices"), __("Actions"));
		}
	},
	async pick_invoices(frm) {
		const r = await frappe.call({
			method: "beeone_app.money.doctype.bank_receipt.bank_receipt.pick_invoices",
			args: { doc: frm.doc },
		});
		for (const row of r.message || []) {
			frm.add_child("payment_details", row);
		}
		frm.refresh_field("payment_details");
	},
});

// T-2788: the command «Заповнити за службою» of the kind «Від служби доставки» — the server adds the received waybills with a debt
// of the service (docs/доставка/гроші-і-проводки.md, «Надходження від служби доставки»).
frappe.ui.form.on("Bank Receipt", {
	refresh(frm) {
		if (frm.doc.docstatus === 0 && frm.doc.operation_kind === "from_delivery_service" && frm.doc.delivery_provider) {
			frm.add_custom_button(__("Заповнити за службою"), () => frm.trigger("fill_by_delivery_service"), __("Actions"));
		}
	},
	fill_by_delivery_service(frm) {
		frappe.call({
			method: "beeone_app.delivery.settlement.fill_receipt_rows",
			args: { doc: frm.doc },
			freeze: true,
		}).then((r) => {
			frm.clear_table("delivery_breakdown");
			(r.message || []).forEach((row) => frm.add_child("delivery_breakdown", row));
			frm.refresh_field("delivery_breakdown");
		});
	},
});
