// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.treeview_settings["Ledger Account"] = {
	breadcrumb: "Ledger",
	root_label: __("Chart of Accounts"),
	title: __("Chart of Accounts"),
	fields: [
		{ fieldname: "code", fieldtype: "Data", label: __("Code"), reqd: 1 },
		{ fieldname: "account_name", fieldtype: "Data", label: __("Account Name"), reqd: 1 },
		{ fieldname: "is_group", fieldtype: "Check", label: __("Is Group") },
	],
	ignore_fields: ["parent_account"],
	get_label(node) {
		return node.data && node.data.code ? `${node.data.code} ${node.data.account_name || ""}` : node.label;
	},
	toolbar: [
		{
			label: __("Create Subaccount"),
			condition: (node) => node.expandable,
			click(node) {
				frappe.route_options = { parent_account: node.data.value };
				frappe.new_doc("Ledger Account", { parent_account: node.data.value });
			},
		},
	],
};
