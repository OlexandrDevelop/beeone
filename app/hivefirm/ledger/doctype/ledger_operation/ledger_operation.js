// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.ui.form.on("Ledger Operation", {
	refresh(frm) {
		frm.set_df_property("document_amount", "read_only", 1);
		frm.set_df_property("owner", "read_only", 1);
		// the comment stays editable in any state
		frm.set_df_property("comment", "read_only", 0);
		frappe.db.count("Organization", { deletion_mark: 0 }).then((count) => {
			frm.toggle_display("organization", count > 1);
		});
		frm.trigger("suggest_contents");
		frm.trigger("arrange_sections");
	},
	// header, "Entries" (Dr/Cr column groups in one row, the platform has no two-row grid), "Additional" tab
	arrange_sections(frm) {
		const grid = frm.fields_dict.entries && frm.fields_dict.entries.grid;
		if (grid) {
			grid.update_docfield_property("account_dr", "columns", 3);
			grid.update_docfield_property("account_cr", "columns", 3);
			grid.update_docfield_property("amount", "columns", 2);
		}
		// responsible, author and comment live together in the "Additional" block
		frm.set_df_property("responsible", "read_only", frm.doc.docstatus === 1 ? 1 : 0);
		frm.toggle_display(["responsible", "owner", "comment"], true);
	},
	suggest_contents(frm) {
		const field = frm.get_field("operation_content");
		if (!field || !field.$input) return;
		frappe
			.call("hivefirm.ledger.doctype.ledger_operation.ledger_operation_form.recent_contents")
			.then((r) => {
				const id = "ledger-operation-recent-contents";
				field.$input.attr("list", id);
				$(`#${id}`).remove();
				const list = $(`<datalist id="${id}"></datalist>`).appendTo(field.$wrapper);
				(r.message || []).forEach((text) => list.append($("<option></option>").attr("value", text)));
			});
	},
	setup(frm) {
		["account_dr", "account_cr"].forEach((field) => {
			frm.set_query(field, "entries", () => ({ filters: { is_group: 0, deletion_mark: 0 } }));
		});
	},
});

const SIDE_FIELDS = {
	dr: ["subconto_dr_1", "subconto_dr_2", "subconto_dr_3"],
	cr: ["subconto_cr_1", "subconto_cr_2", "subconto_cr_3"],
};

// Headers of the subconto cells = names of the kinds of the account; extra cells, quantity and currency are unavailable.
function apply_entry_visibility(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	frappe
		.call({
			method: "hivefirm.ledger.doctype.ledger_operation.ledger_operation_form.entry_visibility",
			args: { account_dr: row.account_dr, account_cr: row.account_cr },
		})
		.then((r) => {
			const info = r.message || {};
			const grid = frm.fields_dict.entries.grid;
			const grid_row = grid.grid_rows_by_docname && grid.grid_rows_by_docname[cdn];
			["dr", "cr"].forEach((side) => {
				const side_info = info[side] || { count: 0, titles: [] };
				SIDE_FIELDS[side].forEach((fieldname, i) => {
					const label = side_info.titles[i];
					if (label) grid.update_docfield_property(fieldname, "label", label);
					if (grid_row) grid_row.toggle_editable(fieldname, i < side_info.count);
				});
				if (grid_row) {
					grid_row.toggle_editable(`qty_${side}`, !!side_info.quantity);
					grid_row.toggle_editable(`currency_${side}`, !!side_info.currency);
					grid_row.toggle_editable(`currency_amount_${side}`, !!side_info.currency);
				}
			});
			frm.refresh_field("entries");
		});
}

frappe.ui.form.on("Ledger Operation Entry", {
	account_dr(frm, cdt, cdn) {
		// the server handler clears the values; the form follows it
		apply_entry_visibility(frm, cdt, cdn);
	},
	account_cr(frm, cdt, cdn) {
		apply_entry_visibility(frm, cdt, cdn);
	},
	form_render(frm, cdt, cdn) {
		apply_entry_visibility(frm, cdt, cdn);
	},
	entries_remove(frm) {
		(frm.doc.entries || []).forEach((row, i) => (row.idx = i + 1));
		frm.refresh_field("entries");
	},
});
