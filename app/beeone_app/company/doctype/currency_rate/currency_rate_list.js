// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Currency Rate list (KOM-050): columns, commands, filter defaults, unloaded-rate banner.
const RATE_LIST = "beeone_app.company.doctype.currency_rate.currency_rate_list";

frappe.listview_settings["Currency Rate"] = {
	add_fields: ["rate_date", "currency", "rate", "multiplicity", "source", "loaded_at"],
	hide_name_column: true,
	order_by: "rate_date desc",

	onload(listview) {
		frappe.call({
			method: `${RATE_LIST}.get_commands`,
			callback: (r) => {
				const available = Object.fromEntries((r.message || []).map((c) => [c.label, c.available]));
				if (available["Скопіювати запис"]) {
					listview.page.add_inner_button(__("Copy Record"), () => copy_record(listview));
				}
				if (available["Завантажити курси"]) {
					listview.page.add_inner_button(__("Load Rates"), () =>
						frappe.set_route("Form", "Currency Rate Import")
					);
				}
			},
		});
		show_warnings(listview);
	},

	// A new record opened with a currency filter gets the currency as its default.
	primary_action() {
		const currency = ((cur_list && cur_list.filter_area && cur_list.filter_area.get()) || [])
			.filter((f) => f[1] === "currency" && f[2] === "=")
			.map((f) => f[3])[0];
		frappe.new_doc("Currency Rate", currency ? { currency } : {});
	},
};

function copy_record(listview) {
	const checked = listview.get_checked_items(true) || [];
	if (checked.length !== 1) {
		frappe.msgprint(__("Select one record"));
		return;
	}
	frappe.call({
		method: `${RATE_LIST}.copy_record`,
		args: { name: checked[0] },
		callback: (r) => {
			if (!r.message) return;
			const { rate_date, currency, rate, multiplicity, source } = r.message;
			frappe.new_doc("Currency Rate", { rate_date, currency, rate, multiplicity, source });
		},
	});
}

function show_warnings(listview) {
	frappe.call({
		method: `${RATE_LIST}.get_warnings`,
		callback: (r) => {
			const warnings = r.message || [];
			const html = warnings.map((w) => `<div>${frappe.utils.escape_html(w)}</div>`).join("");
			if (html) {
				$(listview.page.wrapper).find(".hf-rate-warning").remove();
				$(`<div class="hf-rate-warning alert alert-warning">${html}</div>`).prependTo(
					listview.page.main
				);
			}
		},
	});
}
