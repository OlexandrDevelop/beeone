// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

frappe.query_reports["Settlements Both Books"] = beeone_app.both_books.report({
	method: "beeone_app.ledger.report.settlements_both_books.settlements_both_books",
	key: "counterparty",
	doctype: "Counterparty",
	diff: ["difference"],
	filters: [["by_contract", __("За договорами")], ["by_account", __("За рахунками")]],
});
