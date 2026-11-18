// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-230/231: visibility and access of the header fields — the organization by use_multiple_organizations,
// the currency by use_multi_currency, the rate and multiplicity by a currency other than the accounting one,
// contract by use_contracts, date, requester, payment form, counterparty, contract, basis document,
// cash flow item and document amount are read-only outside the draft state,
// payment date is editable up to full payment (read-only in paid state).
frappe.ui.form.on("Payment Request", {
	refresh(frm) {
		frm.trigger("toggle_header_fields");
	},
	currency(frm) {
		frm.trigger("toggle_header_fields");
	},
	approval_state(frm) {
		frm.trigger("toggle_header_fields");
	},
	async toggle_header_fields(frm) {
		const get = (name) => frappe.db.get_single_value("HiveFirm Settings", name);
		const [multi_org, multi_currency, accounting_currency, use_contracts] = await Promise.all([
			get("use_multiple_organizations"),
			get("use_multi_currency"),
			get("accounting_currency"),
			get("use_contracts"),
		]);
		const foreign = !!frm.doc.currency && frm.doc.currency !== accounting_currency;
		frm.toggle_display("organization", !!multi_org);
		frm.toggle_display("currency", !!multi_currency);
		frm.toggle_display(["exchange_rate", "exchange_multiplicity"], !!multi_currency && foreign);
		frm.toggle_display("contract", !!use_contracts);
		const locked = frm.doc.approval_state && frm.doc.approval_state !== "draft" ? 1 : 0;
		for (const name of [
			"posting_date",
			"requester",
			"cash_kind",
			"counterparty",
			"contract",
			"basis_document_type",
			"basis_document",
			"cash_flow_item",
			"document_amount",
		]) {
			frm.set_df_property(name, "read_only", locked);
		}
		frm.set_df_property("payment_date", "read_only", frm.doc.approval_state === "paid" ? 1 : 0);
	},
});
