// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Reconciliation Act (VZR-005): the commands «Заповнити» (А1, docs/взаєморозрахунки/акт-звірки.md) and «Друк».
// The act is not posted, so the command bar of the form shows these commands as its own ones (beeone.form.COMMANDS).
frappe.provide("hivefirm.settlements");
frappe.provide("beeone.form");

hivefirm.settlements.RECONCILIATION_FILL = "hivefirm.settlements.doctype.reconciliation_act.reconciliation_act.fill";
hivefirm.settlements.RECONCILIATION_FIELDS = ["our_opening", "our_closing", "difference"];

hivefirm.settlements.reconciliation_fill = function (frm) {
	return frappe
		.xcall(hivefirm.settlements.RECONCILIATION_FILL, { doc: frm.doc })
		.then((result) => {
			frm.clear_table("our_records");
			(result.our_records || []).forEach((values) => {
				const row = frm.add_child("our_records");
				["operation_date", "document_type", "document", "description", "our_debit", "our_credit"].forEach((key) => {
					row[key] = values[key];
				});
			});
			hivefirm.settlements.RECONCILIATION_FIELDS.forEach((key) => {
				frm.doc[key] = result[key];
			});
			frm.dirty();
			frm.refresh_fields();
		});
};

hivefirm.settlements.reconciliation_print = async function (frm) {
	const formats = frm.get_print_menu_formats ? await frm.get_print_menu_formats() : [];
	frm.print_doc(formats[0]);
};

beeone.form.COMMANDS = beeone.form.COMMANDS || {};
beeone.form.COMMANDS["Reconciliation Act"] = [
	{
		name: "fill",
		label: __("Заповнити"),
		icon: "list",
		show: (frm) => frm.doc.docstatus === 0 && frm.doc.state === "draft",
		run: (frm) => hivefirm.settlements.reconciliation_fill(frm),
	},
	{
		name: "print",
		label: __("Друк"),
		icon: "printer",
		show: (frm) => !frm.is_new(),
		run: (frm) => hivefirm.settlements.reconciliation_print(frm),
	},
];
