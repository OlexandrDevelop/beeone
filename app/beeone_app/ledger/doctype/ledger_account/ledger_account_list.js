// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

const LEDGER_ACCOUNT_LIST = "beeone_app.ledger.doctype.ledger_account.ledger_account_list";

frappe.listview_settings["Ledger Account"] = {
	add_fields: ["code", "account_name", "account_kind", "is_group", "off_balance", "quantity_accounting", "currency_accounting"],
	hide_name_column: true,
	onload(listview) {
		listview.page.add_inner_button(__("Account Tree"), () => frappe.set_route("Tree", "Ledger Account"));
		listview.page.add_inner_button(__("Classes"), () => show_class_tree(listview));
	},
};

function show_class_tree(listview) {
	const dialog = new frappe.ui.Dialog({
		title: __("Chart of Accounts"),
		fields: [
			{ fieldname: "only_used", fieldtype: "Check", label: __("Only used in entries"), onchange: () => load() },
			{ fieldname: "show_off_balance", fieldtype: "Check", label: __("Show off-balance"), default: 1, onchange: () => load() },
			{ fieldname: "tree", fieldtype: "HTML" },
		],
	});
	const load = () => {
		const values = dialog.get_values() || {};
		frappe.call({
			method: `${LEDGER_ACCOUNT_LIST}.account_tree`,
			args: { only_used: values.only_used ? 1 : 0, show_off_balance: values.show_off_balance ? 1 : 0 },
			callback: (r) => dialog.fields_dict.tree.$wrapper.html(render_tree(r.message || [])),
		});
	};
	dialog.size = "extra-large";
	dialog.show();
	load();
}

function render_tree(classes) {
	const head = ["Code", "Account Name", "Kind", "Q", "C", "OB", "Subconto 1", "Subconto 2", "Subconto 3"]
		.map((h) => `<th>${__(h)}</th>`)
		.join("");
	const mark = (v) => (v ? "✓" : "");
	const body = classes
		.map((c) => {
			const rows = c.accounts
				.map(
					(a) => `<tr class="${a.is_group ? "text-muted" : ""}">
						<td>${frappe.utils.escape_html(a.code)}</td><td>${frappe.utils.escape_html(a.account_name || "")}</td>
						<td>${a.kind}</td><td>${mark(a.quantity_accounting)}</td><td>${mark(a.currency_accounting)}</td><td>${mark(a.off_balance)}</td>
						<td>${frappe.utils.escape_html(a.subconto_1)}</td><td>${frappe.utils.escape_html(a.subconto_2)}</td><td>${frappe.utils.escape_html(a.subconto_3)}</td></tr>`
				)
				.join("");
			return `<tr><th colspan="9">${c.class} ${frappe.utils.escape_html(c.title)}</th></tr>${rows}`;
		})
		.join("");
	return `<table class="table table-bordered"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}
