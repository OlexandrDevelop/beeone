// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Asset Revaluation list (MAI-080): date, number, asset, residual before, fair value, result.
// The residual and the result are derived from the saved fields, so two read-only columns of the list are
// reused for them: `old_cost` shows the residual (cost − wear) and `index` shows the result (fair value − residual).
const AR_LIST_COLUMNS = { old_cost: __("Залишкова до"), index: __("Результат") };

function ar_residual(doc) {
	return flt(doc.old_cost) - flt(doc.old_depreciation);
}

frappe.listview_settings["Asset Revaluation"] = {
	add_fields: ["asset", "old_cost", "old_depreciation", "fair_value", "index", "organization", "docstatus"],
	onload(listview) {
		Object.entries(AR_LIST_COLUMNS).forEach(([fieldname, label]) => {
			const df = frappe.meta.get_docfield("Asset Revaluation", fieldname);
			if (df) {
				df.in_list_view = 1;
				df.label = label;
			}
		});
		const organization = frappe.meta.get_docfield("Asset Revaluation", "organization");
		if (organization) organization.in_standard_filter = 1;
	},
	formatters: {
		old_cost(value, df, doc) {
			return format_currency(ar_residual(doc), doc.currency);
		},
		index(value, df, doc) {
			const result = flt(doc.fair_value) - ar_residual(doc);
			const color = result > 0 ? "green" : result < 0 ? "red" : "gray";
			return `<span class="text-${color === "gray" ? "muted" : color === "green" ? "success" : "danger"}">${format_currency(result, doc.currency)}</span>`;
		},
	},
};
