// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Landed Cost (ZAK-008): the commands «Підібрати накладні» and «Розподілити» of the tab «Накладні та розподіл» (А13).
frappe.provide("beeone_app.purchases");

beeone_app.purchases.LANDED_COST_FORM = "beeone_app.purchases.doctype.landed_cost.landed_cost_form";

beeone_app.purchases.landed_cost_pick = function (frm) {
	const taken = (frm.doc.allocation || []).map((row) => [row.receipt, row.receipt_row]);
	return frappe
		.xcall(`${beeone_app.purchases.LANDED_COST_FORM}.pick_receipts`, {
			organization: frm.doc.organization,
			posting_date: frm.doc.posting_date,
			taken,
		})
		.then((rows) => {
			if (!rows.length) {
				frappe.msgprint(__("Немає проведених накладних для розподілу"));
				return;
			}
			rows.forEach((values) => Object.assign(frm.add_child("allocation"), values));
			frm.dirty();
			frm.refresh_field("allocation");
			return beeone_app.purchases.landed_cost_distribute(frm);
		});
};

beeone_app.purchases.landed_cost_distribute = function (frm) {
	return frappe.xcall(`${beeone_app.purchases.LANDED_COST_FORM}.distribute`, { doc: frm.doc }).then((result) => {
		(frm.doc.allocation || []).forEach((row, i) => {
			row.allocated_amount = result.allocated[i];
		});
		frm.doc.document_amount = result.document_amount;
		frm.doc.vat_amount = result.vat_amount;
		frm.dirty();
		frm.refresh_fields();
	});
};

// the commands are buttons of the command bar of the form (beeone.form.COMMANDS)
frappe.provide("beeone.form");
beeone.form.COMMANDS = beeone.form.COMMANDS || {};
beeone.form.COMMANDS["Landed Cost"] = [
	{
		name: "pick_receipts",
		label: __("Підібрати накладні"),
		icon: "list",
		show: (frm) => frm.doc.docstatus === 0,
		run: (frm) => beeone_app.purchases.landed_cost_pick(frm),
	},
	{
		name: "distribute",
		label: __("Розподілити"),
		icon: "list",
		show: (frm) => frm.doc.docstatus === 0,
		run: (frm) => beeone_app.purchases.landed_cost_distribute(frm),
	},
];
