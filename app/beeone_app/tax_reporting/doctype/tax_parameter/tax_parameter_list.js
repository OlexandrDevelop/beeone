// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

const TAX_PARAMETER_AMOUNT_PARAMETERS = new Set([
	"min_wage",
	"living_wage",
	"ep1_income_limit",
	"ep2_income_limit",
	"ep3_income_limit",
	"vat_registration_limit",
	"pn_threshold_no_request",
	"vat_return_quarterly_limit",
	"profit_return_quarterly_threshold",
	"profit_diff_income_threshold",
]);

function format_tax_parameter_value(value, _df, doc) {
	const number = Number(value);
	const formatted = Number.isFinite(number)
		? number.toLocaleString("uk-UA", { maximumFractionDigits: 4 })
		: value || "";
	const parameter = doc && doc.parameter;
	let unit = "";
	if (parameter === "ep_staff_limit") unit = "осіб";
	else if (parameter === "ssc_max_multiplier" || parameter === "psp_income_multiplier") unit = "×";
	else if (parameter && parameter.endsWith("_hours")) unit = "год";
	else if (parameter && parameter.endsWith("_days")) unit = "дн.";
	else if (TAX_PARAMETER_AMOUNT_PARAMETERS.has(parameter)) unit = "грн";
	else if (parameter && (parameter.endsWith("_rate") || parameter.endsWith("_share"))) unit = "%";
	return unit ? `${formatted} ${unit}` : formatted;
}

frappe.listview_settings["Tax Parameter"] = {
	hide_name_column: true,
	formatters: {
		organization(value) {
			return value || __("All Organizations");
		},
		value: format_tax_parameter_value,
	},
};
