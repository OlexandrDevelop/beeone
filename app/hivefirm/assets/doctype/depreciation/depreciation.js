// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// MAY-02-1: the command «Заповнити» of the form (docs/майно/нарахування-амортизації.md, «Форми»): all assets of the
// organization that pass А1 for the month.
const DEPRECIATION_API = "hivefirm.assets.doctype.depreciation.depreciation_form.";

frappe.ui.form.on("Depreciation", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0) {
			return;
		}
		frm.add_custom_button(__("Заповнити"), () => hivefirm_depreciation_fill(frm));
	},
});

function hivefirm_depreciation_fill(frm) {
	const run = (confirmed) =>
		frappe.call({
			method: DEPRECIATION_API + "fill_assets",
			args: { doc: frm.doc, confirmed: confirmed },
			callback: (r) => {
				if (!r.message) {
					return;
				}
				Object.assign(frm.doc, r.message);
				frm.refresh_fields();
				frm.dirty();
			},
		});
	if ((frm.doc.assets || []).length) {
		frappe.confirm(__("Перезаповнити таблицю «Майно»?"), () => run(["refill_assets"]));
	} else {
		run([]);
	}
}
