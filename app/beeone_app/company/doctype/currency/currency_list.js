// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Currency list (KOM-035): columns from computed data, commands, picker filters.
const CURRENCY_LIST = "beeone_app.company.doctype.currency.currency_list";
const CLASSIFIER_CURRENCY_LIST = "beeone_app.company.doctype.currency.classifier";

// Picker filters and the accounting currency, loaded from the server (get_link_filters).
let currency_choice = { filters: { deletion_mark: 0 }, accounting: null };
function load_choice() {
	frappe.call({
		method: `${CURRENCY_LIST}.get_choice_data`,
		callback: (r) => {
			if (r.message) currency_choice = { filters: r.message.filters, accounting: r.message.accounting };
		},
	});
}

frappe.listview_settings["Currency"] = {
	add_fields: ["currency_name", "title", "symbol", "rate_method", "numeric_code", "deletion_mark"],
	hide_name_column: true,
	order_by: "currency_name asc",

	onload(listview) {
		load_choice();
		frappe.call({
			method: `${CURRENCY_LIST}.get_commands`,
			callback: (r) => {
				const available = Object.fromEntries((r.message || []).map((c) => [c.label, c.available]));
				if (available["Завантажити курси"]) {
					listview.page.add_inner_button(__("Load Rates"), () =>
						frappe.set_route("Form", "Currency Rate Import")
					);
				}
				listview.page.add_inner_button(__("Currency Rates"), () => {
					const currency = (listview.get_checked_items(true) || [])[0];
					frappe.route_options = currency ? { currency } : {};
					frappe.set_route("List", "Currency Rate");
				});
				listview.page.add_inner_button(__("Pick from Classifier"), () => pick_from_classifier(listview));
			},
		});
	},

	// The accounting currency is shown in bold.
	formatters: {
		currency_name(value, df, doc) {
			const text = frappe.utils.escape_html(value || "");
			const accounting = currency_choice.accounting;
			return accounting && (value === accounting || (doc && doc.name === accounting)) ? `<b>${text}</b>` : text;
		},
	},

	// Picker: code, title; not marked for deletion; only the accounting currency when multi-currency is off.
	get_form_link_filters() {
		return currency_choice.filters;
	},
};

function pick_from_classifier(listview) {
	const dialog = new frappe.ui.Dialog({
		title: __("Pick from Classifier"),
		fields: [{ fieldname: "code", fieldtype: "Data", label: __("Code, title or numeric code"), reqd: 1 }],
		primary_action_label: __("Create"),
		primary_action(values) {
			frappe.call({
				method: `${CLASSIFIER_CURRENCY_LIST}.pick_from_classifier`,
				args: { code: values.code },
				callback: (r) => {
					if (!r.message) {
						frappe.msgprint(__("Currency not found in the classifier"));
						return;
					}
					dialog.hide();
					frappe.new_doc("Currency", { ...r.message, currency_name: r.message.code });
				},
			});
		},
	});
	dialog.show();
}
