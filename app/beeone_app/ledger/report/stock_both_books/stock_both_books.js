// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

frappe.query_reports["Stock Both Books"] = beeone_app.both_books.report({
	method: "beeone_app.ledger.report.stock_both_books.stock_both_books",
	key: "item",
	doctype: "Item",
	diff: ["d_qty", "d_amount"],
	with_qty: true,
	filters: [["by_group", __("За групами")], ["by_account", __("За рахунками")]],
});
