// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Stock Count form (SKL-04): the command «Заповнити за обліком» (А19) of the tab «Запаси»; the behaviour of the fields is on the server.
frappe.provide("beeone_app.inventory");

beeone_app.inventory.STOCK_COUNT_FORM = "beeone_app.inventory.doctype.stock_count.stock_count_form";

beeone_app.inventory.stock_count_fill = function (frm, confirmed) {
	return frappe
		.call({ method: `${beeone_app.inventory.STOCK_COUNT_FORM}.fill_by_balances`, args: { doc: frm.doc, confirmed: confirmed || [] } })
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
			if (!(frm.doc.inventory || []).length) return beeone_app.inventory.stock_count_fill(frm);
			frappe.confirm(__("Табличну частину буде перезаповнено. Продовжити?"), () => beeone_app.inventory.stock_count_fill(frm, ["fill_by_balances"]));
		};
		frm.add_custom_button(__("Заповнити за обліком"), action);
		const grid = frm.fields_dict.inventory && frm.fields_dict.inventory.grid;
		if (grid) {
			grid.add_custom_button(__("Заповнити за обліком"), action);
			// T-2549 (інвентаризація-запасів.md «Форми», А21): the accounting balances read again, the counted stay
			grid.add_custom_button(__("Оновити за обліком"), () => beeone_app.inventory.stock_count_refresh(frm));
			// the rows with a deviation only (a view of the table; the document keeps every row)
			grid.add_custom_button(__("Лише відхилення"), () => beeone_app.inventory.stock_count_only_deviations(frm, !frm.__only_deviations));
		}
		if (frm.__only_deviations) setTimeout(() => beeone_app.inventory.stock_count_only_deviations(frm, true), 0);
	},
});

beeone_app.inventory.stock_count_refresh = function (frm) {
	return frappe
		.call({ method: `${beeone_app.inventory.STOCK_COUNT_FORM}.refresh_balances`, args: { doc: frm.doc } })
		.then((r) => {
			const doc = r.message;
			if (!doc) return;
			(doc.inventory || []).forEach((row, i) => {
				const local = (frm.doc.inventory || [])[i];
				if (local) ["accounting_qty", "deviation_qty", "deviation_amount"].forEach((f) => (local[f] = row[f]));
			});
			["surplus_amount", "shortage_amount", "stale_balances"].forEach((f) => (frm.doc[f] = doc[f]));
			frm.dirty();
			frm.refresh_fields();
		});
};

beeone_app.inventory.stock_count_only_deviations = function (frm, on) {
	const grid = frm.fields_dict.inventory && frm.fields_dict.inventory.grid;
	if (!grid) return;
	frm.__only_deviations = on;
	(grid.grid_rows || []).forEach((row) => {
		const show = !on || Math.abs(flt(row.doc.deviation_qty)) > 1e-9;
		row.wrapper && row.wrapper.toggle(show);
	});
	const button = grid.custom_buttons[__("Лише відхилення")];
	button && button.toggleClass("btn-primary", !!on);
};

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
