// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// GRO-207: commands of the payment order by state («Передати в банк», «Повернути»); the state is read-only
// (changed by the commands and by the system only); after the transfer to the bank the amounts, rows, accounts and
// counterparty are read-only, only the comment stays editable in «Передано в банк»; «Оплачено» is read-only.
const COMMANDS_PAYMENT_ORDER = {
	"Передати в банк": "send_to_bank",
	"Повернути": "return_order",
};
const PATH_PAYMENT_ORDER = "beeone_app.money.doctype.payment_order.payment_order.";
// GRO-208: «Створити списання» (Payment Order → Bank Payment, GRO-171) is available in «Підготовлено» and «Передано в банк»
const BANK_PAYMENT_STATES = ["prepared", "sent"];
const MAKE_BANK_PAYMENT = "beeone_app.money.doctype.bank_payment.bank_payment.make_from_payment_order";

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
		if (BANK_PAYMENT_STATES.includes(frm.doc.order_state)) {
			frm.add_custom_button(__("Створити списання"), async () => {
				const doc = await frappe.xcall(MAKE_BANK_PAYMENT, { source_name: frm.doc.name });
				frappe.model.sync(doc);
				frappe.set_route("Form", doc.doctype, doc.name);
			});
		}
		// GRO-211: «Друк» — the print form «Платіжне доручення» (payment_order_print, GRO-209)
		frm.add_custom_button(__("Друк"), () => {
			// disabled on the site: the main form of the document
			const own = "payment_order_print";
			const format = frappe.meta.get_print_formats(frm.doctype).includes(own) ? own : frm.meta.default_print_format;
			const url = frappe.urllib.get_full_url(
				"/printview?" + $.param({ doctype: frm.doctype, name: frm.doc.name, format, no_letterhead: 1 })
			);
			window.open(url);
		});
		const names = await frappe.xcall(PATH_PAYMENT_ORDER + "get_commands", { name: frm.doc.name });
		for (const label of names) {
			frm.add_custom_button(
				__(label),
				() => frappe.xcall(PATH_PAYMENT_ORDER + COMMANDS_PAYMENT_ORDER[label], { name: frm.doc.name }).then(() => frm.reload_doc()),
				__("Команди")
			);
		}
	},
});
