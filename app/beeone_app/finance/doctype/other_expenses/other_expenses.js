// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Other Expenses form (FIN-414): header, table «Витрати», totals, commands «Провести» and «Створити оплату»
// (a group of the three FIN-413 targets, only for a posted document). No print forms.

const PAYMENT_TARGETS = [
	["Cash Payment", "Видаток з каси"],
	["Bank Payment", "Списання з рахунку"],
	["Payment Order", "Платіжне доручення"],
];
const PAYMENT_METHOD = "beeone_app.finance.basis.make_payment_from_other_expenses";

function create_payment(frm, target) {
	frappe.call({ method: PAYMENT_METHOD, args: { source_name: frm.doc.name, target_doctype: target } }).then((r) => {
		if (!r.message) return;
		const doc = frappe.model.sync(r.message)[0];
		frappe.set_route("Form", doc.doctype, doc.name);
	});
}

async function toggle_header_fields(frm) {
	const get = (name) => frappe.db.get_single_value("BeeOne Settings", name);
	const [multi_org, multi_currency, accounting_currency, use_contracts, use_production] = await Promise.all([
		get("use_multiple_organizations"),
		get("use_multi_currency"),
		get("accounting_currency"),
		get("use_contracts"),
		get("use_production"),
	]);
	const foreign = !!frm.doc.currency && frm.doc.currency !== accounting_currency;
	frm.toggle_display("organization", !!multi_org);
	frm.toggle_display("contract", !!use_contracts);
	frm.toggle_display("currency", !!multi_currency);
	frm.toggle_display(["exchange_rate", "exchange_multiplicity"], !!multi_currency && foreign);
	const grid = frm.fields_dict.expenses && frm.fields_dict.expenses.grid;
	if (grid) grid.update_docfield_property("production_order", "hidden", use_production ? 0 : 1);
	const units = await frappe.db.count("Business Unit", { unit_type: "department", deletion_mark: 0 });
	frm.toggle_display("department", units > 1);
	if (grid) grid.update_docfield_property("department", "hidden", units > 1 ? 0 : 1);
}

frappe.ui.form.on("Other Expenses", {
	refresh(frm) {
		frm.set_df_property("document_amount", "read_only", 1);
		frm.set_df_property("vat_total", "read_only", 1);
		toggle_header_fields(frm);
		if (frm.is_new() || frm.doc.deletion_mark) return;
		// «Провести» replaces the standard «Submit»
		if (frm.doc.docstatus === 0) {
			frm.page.set_primary_action(__("Провести"), () => frm.savesubmit());
		}
		if (frm.doc.docstatus === 1) {
			PAYMENT_TARGETS.forEach(([target, label]) => {
				frm.add_custom_button(__(label), () => create_payment(frm, target), __("Створити оплату"));
			});
		}
	},
	currency(frm) {
		toggle_header_fields(frm);
	},
});
