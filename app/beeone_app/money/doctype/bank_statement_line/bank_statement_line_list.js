// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Bank Statement Line list (GRO-269): columns date, account, amount, counterparty, purpose, state; filters account,
// period, state; indicators new - yellow, matched - green, posted - grey, skipped - light grey, a line with
// an error - red (priority); commands over the selected lines.
const HF_BSL_LIST_COMMANDS = "beeone_app.money.doctype.bank_statement_line.bank_statement_line_commands";

frappe.listview_settings["Bank Statement Line"] = {
	add_fields: [
		"operation_date",
		"bank_account",
		"amount",
		"currency",
		"counterparty",
		"counterparty_name",
		"payment_purpose",
		"line_state",
		"error_message",
	],
	hide_name_column: true,
	order_by: "operation_date desc",
	// a pair [label, colour, filter] per state; colours are the Frappe indicator colours
	get_indicator(doc) {
		if (doc.error_message) return [__("Error"), "red", "error_message,is,set"];
		const states = {
			new: [__("New"), "yellow"],
			matched: [__("Matched"), "green"],
			posted: [__("Document created"), "grey"],
			skipped: [__("Skipped"), "light-gray"],
		};
		const s = states[doc.line_state];
		return s ? [s[0], s[1], `line_state,=,${doc.line_state}`] : null;
	},

	onload(listview) {
		// filters: account, period, state
		const field_filter = (fieldname, label, fieldtype, options, operator) =>
			listview.page.add_field?.({
				fieldname: `hf_${fieldname}`,
				label,
				fieldtype,
				options,
				change() {
					const value = this.get_value();
					listview.filter_area.remove(fieldname);
					if (value) listview.filter_area.add([[listview.doctype, fieldname, operator, value]]);
				},
			});
		field_filter("bank_account", __("Bank Account"), "Link", "Bank Account", "=");
		field_filter("line_state", __("Line State"), "Select", "\nnew\nmatched\nposted\nskipped", "=");
		listview.page.add_field?.({
			fieldname: "operation_period",
			label: __("Period"),
			fieldtype: "DateRange",
			change() {
				const value = this.get_value();
				listview.filter_area.remove("operation_date");
				if (value && value.length === 2) {
					listview.filter_area.add([[listview.doctype, "operation_date", "between", value]]);
				}
			},
		});

		frappe.xcall(`${HF_BSL_LIST_COMMANDS}.available_commands`).then((commands) => {
			const run = (command, method, args) => {
				const names = listview.get_checked_items(true);
				if (!names.length) {
					frappe.msgprint(__("Select the lines"));
					return;
				}
				frappe
					.xcall(`${HF_BSL_LIST_COMMANDS}.${method}`, { names, ...(args || {}) })
					.then((r) => {
						const rows = (r.error_rows || [])
							.map((e) => frappe.utils.escape_html(`${e.line ? e.line + ": " : ""}${e.message}`))
							.join("<br>");
						frappe.msgprint({
							title: __(command),
							indicator: r.errors ? "orange" : "green",
							message:
								`${__("Processed")}: ${r.processed}; ${__("Skipped")}: ${r.skipped}; ` +
								`${__("Errors")}: ${r.errors}` +
								(rows ? `<br><br>${rows}` : ""),
						});
						listview.refresh();
					});
			};
			const buttons = [
				["recognize", __("Recognize"), () => run("Recognize", "recognize")],
				["create_documents", __("Create documents"), () => run("Create documents", "create_documents")],
				["skip", __("Skip"), () => run("Skip", "skip")],
				["return", __("Return"), () => run("Return", "return_lines")],
				["cancel_import", __("Cancel import"), () => {
					frappe.confirm(__("Delete the selected lines without documents?"), () =>
						run("Cancel import", "cancel_import_lines")
					);
				}],
			];
			for (const [command, label, action] of buttons) {
				if (commands.includes(command)) listview.page.add_actions_menu_item(label, action, false);
			}
		});
	},
};
