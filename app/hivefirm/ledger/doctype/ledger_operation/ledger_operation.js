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
});
