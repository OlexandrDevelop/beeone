// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Bank Account list (KOM-096): quick filters «Організації» / «Контрагенти», owner filter,
// «Лише діючі» on by default, sort by owner then IBAN, owner shown by title.
const BANK_ACCOUNT = "hivefirm.company.doctype.bank_account.bank_account";

frappe.listview_settings["Bank Account"] = {
	add_fields: ["iban", "bank", "currency", "owner_type", "owner_doctype", "owner", "is_closed", "deletion_mark"],
	hide_name_column: true,
	order_by: "owner asc, iban asc",

	onload(listview) {
		const has_state = frappe.route_options || listview.filter_area.exists(["Bank Account", "is_closed", "=", 1]);
		if (!has_state) {
			listview.filter_area.add([
				["Bank Account", "is_closed", "=", 0],
				["Bank Account", "deletion_mark", "=", 0],
			]);
		}
		frappe.call({
			method: `${BANK_ACCOUNT}.get_quick_filters`,
			callback(r) {
				(r.message || []).forEach((q) => {
					listview.page.add_inner_button(q.label, () => {
						Object.entries(q.filters).forEach(([field, value]) => {
							listview.filter_area.remove(field);
							listview.filter_area.add([["Bank Account", field, "=", value]]);
						});
					}, __("Quick filters"));
				});
			},
		});
		listview.page.add_inner_button(__("Лише діючі"), () => {
			listview.filter_area.remove("is_closed");
			listview.filter_area.remove("deletion_mark");
			listview.filter_area.add([
				["Bank Account", "is_closed", "=", 0],
				["Bank Account", "deletion_mark", "=", 0],
			]);
		}, __("Quick filters"));
	},

	refresh(listview) {
		const names = (listview.data || []).map((d) => d.name);
		if (!names.length) return;
		frappe.call({
			method: `${BANK_ACCOUNT}.get_owner_titles`,
			args: { names },
			callback(r) {
				const titles = r.message || {};
				listview.$result.find(".list-row-container").each(function (i) {
					const d = listview.data[i];
					if (!d || !titles[d.name]) return;
					$(this).find(`[data-filter="owner,=,${d.owner}"]`).text(titles[d.name]);
				});
			},
		});
	},

	// Picker: closed and marked accounts hidden
	get_form_link_filters() {
		return { is_closed: 0, deletion_mark: 0 };
	},
};
