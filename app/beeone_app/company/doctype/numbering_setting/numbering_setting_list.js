// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// KOM-169. Source of truth: docs/компанія/нумерація.md, «Форми».
// Numbering rule list: columns, search by document type, bulk action for all organizations.
var NUMBERING = "beeone_app.company.numbering";

frappe.listview_settings["Numbering Setting"] = {
	add_fields: ["ref_doctype", "scope", "prefix", "digits", "reset"],
	hide_name_column: true,
	order_by: "ref_doctype asc, scope asc",

	onload(listview) {
		// Search by document type.
		listview.page.add_field(
			{
				fieldname: "ref_doctype",
				fieldtype: "Link",
				options: "DocType",
				label: __("Document Type"),
				change() {
					listview.filter_area.remove("ref_doctype");
					if (this.get_value()) listview.filter_area.add([["Numbering Setting", "ref_doctype", "=", this.get_value()]]);
				},
			},
			true
		);
		listview.page.add_inner_button(__("Create Rules for All Organizations"), () =>
			create_rules(listview)
		);
	},
};

function create_rules(listview) {
	const filter = (listview.filter_area.get() || []).find((f) => f[1] === "ref_doctype");
	const ask = (ref_doctype) =>
		frappe
			.call({ method: `${NUMBERING}.create_rules_for_organizations`, args: { ref_doctype } })
			.then((r) => {
				frappe.show_alert({ message: __("Rules created: {0}", [r.message || 0]), indicator: "green" });
				listview.refresh();
			});
	if (filter && filter[3] && filter[2] === "=") return ask(filter[3]);
	frappe.prompt(
		{ fieldname: "ref_doctype", fieldtype: "Link", options: "DocType", label: __("Document Type"), reqd: 1 },
		(values) => ask(values.ref_doctype),
		__("Create Rules for All Organizations")
	);
}
