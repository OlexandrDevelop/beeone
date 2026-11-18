// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Manual Operation form (FIN-479): header, «Проводки» with subconto columns shown by the accounts of the row,
// command «Провести». The document has no «Створити на підставі» buttons.

const SIDES = { debit: "debit_account", credit: "credit_account" };
const DYNAMIC_TITLE = "Документ розрахунків";
const account_cache = {};

// Subconto kinds (up to three) and the quantity / currency flags of a Management Account.
function load_account(account) {
	if (!account) return Promise.resolve({ subconto: [], quantity_accounting: 0, currency_accounting: 0 });
	if (!account_cache[account]) {
		account_cache[account] = frappe.db
			.get_doc("Management Account", account)
			.then((doc) => ({
				subconto: (doc.subconto || []).slice(0, 3),
				quantity_accounting: doc.quantity_accounting ? 1 : 0,
				currency_accounting: doc.currency_accounting ? 1 : 0,
			}));
	}
	return account_cache[account];
}

function subconto_title(kind) {
	return kind.is_dynamic || !kind.reference_doctype ? __(DYNAMIC_TITLE) : __(kind.reference_doctype);
}

// Shows the subconto cells defined on the accounts, quantity and currency columns by the accounting flags.
function apply_row_visibility(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	const grid = frm.fields_dict.entries && frm.fields_dict.entries.grid;
	if (!row || !grid) return;
	Promise.all([load_account(row.debit_account), load_account(row.credit_account)]).then(([debit, credit]) => {
		const info = { debit, credit };
		const grid_row = grid.grid_rows_by_docname && grid.grid_rows_by_docname[cdn];
		Object.keys(SIDES).forEach((side) => {
			for (let n = 1; n <= 3; n++) {
				const fieldname = `subconto_${side}_${n}`;
				const kind = info[side].subconto[n - 1];
				if (kind) grid.update_docfield_property(fieldname, "label", subconto_title(kind));
				if (grid_row) grid_row.toggle_display(fieldname, !!kind);
			}
		});
		const quantity = debit.quantity_accounting || credit.quantity_accounting;
		const currency = debit.currency_accounting || credit.currency_accounting;
		if (grid_row) {
			grid_row.toggle_display("quantity", !!quantity);
			grid_row.toggle_display("currency", !!currency);
			grid_row.toggle_display("currency_amount", !!currency);
		}
	});
}

frappe.ui.form.on("Manual Operation", {
	setup(frm) {
		Object.values(SIDES).forEach((field) => {
			frm.set_query(field, "entries", () => ({ filters: { is_group: 0, deletion_mark: 0 } }));
		});
	},
	refresh(frm) {
		frm.set_df_property("total_amount", "read_only", 1);
		// the organization is shown when there is more than one
		frappe.db.count("Organization", { deletion_mark: 0 }).then((count) => {
			frm.toggle_display("organization", count > 1);
		});
		// «Провести» replaces the standard «Submit»
		if (!frm.is_new() && frm.doc.docstatus === 0 && !frm.doc.deletion_mark) {
			frm.page.set_primary_action(__("Провести"), () => frm.savesubmit());
		}
		(frm.doc.entries || []).forEach((row) => apply_row_visibility(frm, row.doctype, row.name));
	},
	content(frm) {
		(frm.doc.entries || []).forEach((row) => {
			if (!row.entry_content) frappe.model.set_value(row.doctype, row.name, "entry_content", frm.doc.content);
		});
	},
});

frappe.ui.form.on("Manual Operation Entry", {
	debit_account(frm, cdt, cdn) {
		apply_row_visibility(frm, cdt, cdn);
	},
	credit_account(frm, cdt, cdn) {
		apply_row_visibility(frm, cdt, cdn);
	},
	form_render(frm, cdt, cdn) {
		apply_row_visibility(frm, cdt, cdn);
	},
});
