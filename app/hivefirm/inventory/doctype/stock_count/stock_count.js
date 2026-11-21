// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stock Count form (SKL-04): the command «Заповнити за обліком» (А19) of the tab «Запаси»; the behaviour of the fields is on the server.
frappe.provide("hivefirm.inventory");

hivefirm.inventory.STOCK_COUNT_FORM = "hivefirm.inventory.doctype.stock_count.stock_count_form";

hivefirm.inventory.stock_count_fill = function (frm, confirmed) {
	return frappe
		.call({ method: `${hivefirm.inventory.STOCK_COUNT_FORM}.fill_by_balances`, args: { doc: frm.doc, confirmed: confirmed || [] } })
		.then((r) => {
			const doc = r.message;
			if (!doc) return;
			["inventory", "surplus_amount", "shortage_amount", "stale_balances"].forEach((fieldname) => {
				if (doc[fieldname] === undefined) return;
				if (fieldname === "inventory") {
					frm.clear_table("inventory");
					(doc.inventory || []).forEach((row) => {
						const { name, parent, parentfield, parenttype, doctype, idx, ...values } = row;
						Object.assign(frm.add_child("inventory"), values);
					});
				} else {
					frm.doc[fieldname] = doc[fieldname];
				}
			});
			frm.dirty();
			frm.refresh_fields();
		});
};

frappe.ui.form.on("Stock Count", {
	refresh(frm) {
		if (cint(frm.doc.docstatus) !== 0) return;
		const action = () => {
			if (!(frm.doc.inventory || []).length) return hivefirm.inventory.stock_count_fill(frm);
			frappe.confirm(__("Табличну частину буде перезаповнено. Продовжити?"), () => hivefirm.inventory.stock_count_fill(frm, ["fill_by_balances"]));
		};
		frm.add_custom_button(__("Заповнити за обліком"), action);
		if (frm.fields_dict.inventory && frm.fields_dict.inventory.grid) {
			frm.fields_dict.inventory.grid.add_custom_button(__("Заповнити за обліком"), action);
		}
	},
});

frappe.ui.form.on("Stock Count Item", {
	actual_qty(frm, cdt, cdn) {
		const row = locals[cdt] && locals[cdt][cdn];
		if (!row) return;
		const acct = flt(row.accounting_qty);
		const act = flt(row.actual_qty);
		const cost = flt(row.unit_cost);
		const diff = act - acct;
		frappe.model.set_value(cdt, cdn, "deviation_qty", diff);
		frappe.model.set_value(cdt, cdn, "deviation_amount", Math.round(diff * cost * 100) / 100);
	},
});
