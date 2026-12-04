// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Bank Statement Line form (GRO-269): view only, the counterparty and the contract are corrected by hand until
// the document is created; commands «Пропустити» / «Повернути» (docs/гроші/рядок-банківської-виписки.md).
const HF_BSL_COMMANDS = "beeone_app.money.doctype.bank_statement_line.bank_statement_line_commands";

frappe.ui.form.on("Bank Statement Line", {
	refresh(frm) {
		if (frm.is_new()) return;
		frappe.xcall(`${HF_BSL_COMMANDS}.available_commands`).then((commands) => {
			const run = (method) =>
				frappe
					.xcall(`${HF_BSL_COMMANDS}.${method}`, { names: [frm.doc.name] })
					.then((r) => {
						if (r.errors) {
							frappe.msgprint({
								title: __("Errors"),
								indicator: "red",
								message: r.error_rows.map((e) => frappe.utils.escape_html(e.message)).join("<br>"),
							});
						}
						return frm.reload_doc();
					});
			if (commands.includes("skip") && ["new", "matched"].includes(frm.doc.line_state)) {
				frm.add_custom_button(__("Skip"), () => run("skip"));
			}
			if (commands.includes("return") && frm.doc.line_state === "skipped") {
				frm.add_custom_button(__("Return"), () => run("return_lines"));
			}
		});
	},
});
