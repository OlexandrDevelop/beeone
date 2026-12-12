frappe.query_reports["Fixed Asset Card"] = {
	filters: [
		{ fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
		{ fieldname: "report_date", label: __("As Of Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
		{ fieldname: "asset", label: __("Asset"), fieldtype: "Link", options: "Fixed Asset" },
		{
			fieldname: "asset_group",
			label: __("Asset Group"),
			fieldtype: "Select",
			options: "\nland\nbuildings\nmachinery\nvehicles\ntools_furniture\nother_fixed\nlow_value\nintangible\nland_improvements\nanimals\nperennials\nlibrary\ntemporary_structures\nnatural_resources_tangible\nreturnable_containers\nrental_items\nother_tangible",
		},
		{ fieldname: "department", label: __("Department"), fieldtype: "Link", options: "Business Unit" },
		{ fieldname: "responsible", label: __("Accountable Person"), fieldtype: "Link", options: "Employee" },
		{
			fieldname: "variant",
			label: __("Variant"),
			fieldtype: "Select",
			options: "Asset Card (OZ-6)\nCards By Department",
			default: "Asset Card (OZ-6)",
		},
	],
};
