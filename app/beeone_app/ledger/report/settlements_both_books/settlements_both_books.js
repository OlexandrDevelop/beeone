// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

(() => {
	// the common part is in public/js/beeone_both_books.js
	const common = () =>
		beeone_app.both_books.report({
			method: "beeone_app.ledger.report.settlements_both_books.settlements_both_books",
			key: "counterparty",
			doctype: "Counterparty",
			diff: ["difference"],
		});

	frappe.query_reports["Settlements Both Books"] = {
		filters: [
			{ fieldname: "date", label: __("На дату"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
			{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
			{ fieldname: "counterparty", label: __("Counterparty"), fieldtype: "Link", options: "Counterparty" },
			{ fieldname: "only_diff", label: __("Лише з різницею"), fieldtype: "Check", default: 0 },
			{ fieldname: "by_contract", label: __("За договорами"), fieldtype: "Check", default: 0 },
			{ fieldname: "by_account", label: __("За рахунками"), fieldtype: "Check", default: 0 },
		],
		tree: true,
		name_field: "title",
		initial_depth: 3,
		formatter: (...args) => common().formatter(...args),
		onload: (report) => common().onload(report),
	};
})();
