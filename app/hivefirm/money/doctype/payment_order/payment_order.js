// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// GRO-207: commands of the payment order by state («Передати в банк», «Повернути»); the state is read-only
// (changed by the commands and by the system only); after the transfer to the bank the amounts, rows, accounts and
// counterparty are read-only, only the comment stays editable in «Передано в банк»; «Оплачено» is read-only.
const COMMANDS = {
	"Передати в банк": "send_to_bank",
	"Повернути": "return_order",
};
const PATH = "hivefirm.money.doctype.payment_order.payment_order.";

frappe.ui.form.on("Payment Order", {
	refresh(frm) {
		frm.trigger("lock_fields");
		frm.trigger("add_commands");
	},
	order_state(frm) {
		frm.trigger("lock_fields");
	},
	lock_fields(frm) {
		const state = frm.doc.order_state;
		const locked = state === "sent" || state === "paid" ? 1 : 0;
		for (const df of frm.meta.fields) {
			if (["Section Break", "Column Break", "Tab Break", "HTML", "Button", "Heading"].includes(df.fieldtype)) {
				continue;
			}
			if (df.fieldname === "comment") {
				frm.set_df_property("comment", "read_only", state === "paid" ? 1 : 0);
			} else if (df.fieldname === "order_state" || df.fieldname === "bank_payment") {
				frm.set_df_property(df.fieldname, "read_only", 1);
			} else if (locked) {
				frm.set_df_property(df.fieldname, "read_only", 1);
			}
		}
		if (locked) {
			for (const table of ["payment_details", "taxes"]) {
				frm.set_df_property(table, "cannot_add_rows", 1);
				frm.set_df_property(table, "cannot_delete_rows", 1);
			}
		}
	},
	async add_commands(frm) {
		if (frm.is_new()) {
			return;
		}
		const names = await frappe.xcall(PATH + "get_commands", { name: frm.doc.name });
		for (const label of names) {
			frm.add_custom_button(
				__(label),
				() => frappe.xcall(PATH + COMMANDS[label], { name: frm.doc.name }).then(() => frm.reload_doc()),
				__("Команди")
			);
		}
	},
});
