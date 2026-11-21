// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// MAY-02-1: the command «Заповнити» of the form (docs/майно/нарахування-амортизації.md, «Форми»): all assets of the
// organization that pass А1 for the month.
const DEPRECIATION_API = "hivefirm.assets.doctype.depreciation.depreciation_form.";

// a button of the command bar of the form (the draft only)
frappe.provide("beeone.form");
beeone.form.COMMANDS = beeone.form.COMMANDS || {};
beeone.form.COMMANDS["Depreciation"] = [
	{
		name: "fill",
		label: __("Заповнити"),
		icon: "list",
		show: (frm) => frm.doc.docstatus === 0,
		run: (frm) => hivefirm_depreciation_fill(frm),
	},
];

function hivefirm_depreciation_fill(frm) {
	const run = (confirmed) =>
		frappe.call({
			method: DEPRECIATION_API + "fill_assets",
			args: { doc: frm.doc, confirmed: confirmed },
			callback: (r) => {
				if (!r.message) {
					return;
				}
				// the rows of the server become rows of the form model (a row copied as is would have no name in the model)
				frm.clear_table("assets");
				for (const values of r.message.assets || []) {
					const row = frm.add_child("assets");
					for (const [key, value] of Object.entries(values)) {
						if (!["name", "parent", "parentfield", "parenttype", "doctype", "idx"].includes(key)) {
							row[key] = value;
						}
					}
				}
				frm.refresh_field("assets");
				frm.dirty();
			},
		});
	if ((frm.doc.assets || []).length) {
		frappe.confirm(__("Перезаповнити таблицю «Майно»?"), () => run(["refill_assets"]));
	} else {
		run([]);
	}
}
