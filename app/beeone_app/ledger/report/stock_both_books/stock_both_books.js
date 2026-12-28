// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

(() => {
	// the common part is in public/js/beeone_both_books.js
	const common = () =>
		beeone_app.both_books.report({
			method: "beeone_app.ledger.report.stock_both_books.stock_both_books",
			key: "item",
			doctype: "Item",
			diff: ["d_qty", "d_amount"],
			with_qty: true,
		});

	frappe.query_reports["Stock Both Books"] = {
		filters: [
			{ fieldname: "date", label: __("На дату"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
			{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
			{ fieldname: "item", label: __("Item"), fieldtype: "Link", options: "Item" },
			{ fieldname: "only_diff", label: __("Лише з різницею"), fieldtype: "Check", default: 0 },
			{ fieldname: "by_group", label: __("За групами"), fieldtype: "Check", default: 0 },
			{ fieldname: "by_account", label: __("За рахунками"), fieldtype: "Check", default: 0 },
		],
		tree: true,
		name_field: "title",
		initial_depth: 3,
		formatter: (...args) => common().formatter(...args),
		onload: (report) => common().onload(report),
	};
})();
