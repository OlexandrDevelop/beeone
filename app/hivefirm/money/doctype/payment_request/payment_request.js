// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-230/231: visibility and access of the header fields — the organization by use_multiple_organizations,
// the currency by use_multi_currency, the rate and multiplicity by a currency other than the accounting one,
// contract by use_contracts, date, requester, payment form, counterparty, contract, basis document,
// cash flow item and document amount are read-only outside the draft state,
// payment date is editable up to full payment (read-only in paid state).
// GRO-234: commands of the approval by state, the rejection reason (visible and mandatory only when rejected),
// the state, approved by and approved at are read-only (changed by the commands only); in the approved state
// the amount, payment date, purpose and comment stay editable in place, in the other non-draft states they are locked.
// GRO-240: the form groups «Платіж» and «Погодження» are the Section Breaks of payment_request.json;
// the commands (GRO-234) and «Створити платіж» (GRO-238) are below.
const COMMANDS_PAYMENT_REQUEST = {
	"Подати на погодження": "submit_for_approval",
	"Погодити": "approve",
	"Відхилити": "reject",
	"Скасувати погодження": "unapprove",
	"Повернути в чернетку": "return_to_draft",
};
const PATH_PAYMENT_REQUEST = "hivefirm.money.doctype.payment_request.payment_request.";
const BASIS_PATH = "hivefirm.money.doctype.payment_request.payment_request_basis.";

frappe.provide("beeone.form");
beeone.form.COMMANDS = beeone.form.COMMANDS || {};
beeone.form.COMMANDS["Payment Request"] = Object.keys(COMMANDS_PAYMENT_REQUEST).map((label) => ({
	name: "approval-" + COMMANDS_PAYMENT_REQUEST[label],
	label: __(label),
	icon: "check",
	show: (frm) => (frm.hf_commands || []).includes(label),
	run: (frm) => hivefirm_payment_request_command(frm, label),
}));

// a command of the approval state machine (the state is changed by the commands only); called by the buttons of the command bar
function hivefirm_payment_request_command(frm, label) {
	const call = (args) =>
		frappe.xcall(PATH_PAYMENT_REQUEST + COMMANDS_PAYMENT_REQUEST[label], { name: frm.doc.name, ...args }).then(() => frm.reload_doc());
	if (label === "Відхилити") {
		frappe.prompt(
			{ fieldname: "reason", fieldtype: "Data", label: __("Причина відхилення"), reqd: 1 },
			(values) => call({ reason: values.reason }),
			__("Відхилити")
		);
	} else {
		call({});
	}
}

frappe.ui.form.on("Payment Request", {
	refresh(frm) {
		frm.trigger("toggle_header_fields");
		frm.trigger("add_commands");
		frm.trigger("add_create_payment");
	},
	async add_commands(frm) {
		frm.hf_commands = [];
		if (frm.is_new()) {
			return;
		}
		// the commands of the state are buttons of the command bar of the form (beeone.form.COMMANDS below)
		frm.hf_commands = await frappe.xcall(PATH_PAYMENT_REQUEST + "get_commands", { name: frm.doc.name });
		if (beeone.form.render_bar) {
			beeone.form.render_bar(frm);
		}
	},
	// GRO-238: «Створити платіж» — visible only in the approved state with a balance to pay;
	// cash → Cash Payment, bank → Bank Payment
	add_create_payment(frm) {
		const balance = flt(frm.doc.document_amount) - flt(frm.doc.paid_amount);
		if (frm.is_new() || frm.doc.approval_state !== "approved" || balance <= 0) {
			return;
		}
		frm.add_custom_button(__("Створити платіж"), async () => {
			const doc = await frappe.xcall(BASIS_PATH + "create_payment", { source_name: frm.doc.name });
			frappe.model.sync(doc);
			frappe.set_route("Form", doc.doctype, doc.name);
		});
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
		const state = frm.doc.approval_state;
		const locked = state && state !== "draft" ? 1 : 0;
		for (const name of [
			"posting_date",
			"requester",
			"cash_kind",
			"counterparty",
			"contract",
			"basis_document_type",
			"basis_document",
			"cash_flow_item",
		]) {
			frm.set_df_property(name, "read_only", locked);
		}
		// editable in place while approved, locked in pending, rejected and paid
		const inPlace = state === "approved" ? 0 : locked;
		frm.set_df_property("document_amount", "read_only", inPlace);
		frm.set_df_property("payment_purpose", "read_only", inPlace);
		frm.set_df_property("comment", "read_only", inPlace);
		frm.set_df_property("payment_date", "read_only", state === "paid" ? 1 : 0);
		for (const name of ["approval_state", "approved_by", "approved_at"]) {
			frm.set_df_property(name, "read_only", 1);
		}
		const rejected = state === "rejected";
		frm.toggle_display("rejection_reason", rejected);
		frm.toggle_reqd("rejection_reason", rejected);
		frm.set_df_property("rejection_reason", "read_only", 1);
	},
});
