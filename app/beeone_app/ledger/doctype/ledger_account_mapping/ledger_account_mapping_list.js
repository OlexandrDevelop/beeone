// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-047: list of the Ledger Account Mapping with tabs by purpose.
// Source: docs/бухоблік/рахунки-обліку.md (Хто пише; Форма запису › Призначення).
const LEDGER_ACCOUNT_MAPPING_LIST = "beeone_app.ledger.doctype.ledger_account_mapping.ledger_account_mapping_list";
const MAPPING_COLUMNS = ["account_purpose", "organization", "object", "warehouse", "account", "currency_account", "expense_element"];
const MAPPING_DELETE_ROLES = ["Бухгалтер", "Адміністратор"];

function active_purpose(listview) {
	const filter = listview.filter_area.get().find((f) => f[1] === "account_purpose" && f[2] === "=");
	return filter ? filter[3] : null;
}

function render_tabs(listview) {
	frappe.call({
		method: `${LEDGER_ACCOUNT_MAPPING_LIST}.mapping_tabs`,
		callback: (r) => {
			const active = active_purpose(listview);
			if (listview.$purpose_tabs) listview.$purpose_tabs.remove();
			listview.$purpose_tabs = $('<ul class="nav nav-tabs mb-3"></ul>').insertBefore(listview.$result);
			(r.message || []).forEach((tab) => {
				const cls = tab.purpose === active ? "active" : "";
				const $tab = $(
					`<li class="nav-item"><a class="nav-link ${cls}" href="#">${frappe.utils.escape_html(__(tab.label))} (${tab.count})</a></li>`
				);
				$tab.on("click", (e) => {
					e.preventDefault();
					listview.filter_area.remove("account_purpose");
					listview.filter_area.add([["Ledger Account Mapping", "account_purpose", "=", tab.purpose]]);
				});
				listview.$purpose_tabs.append($tab);
			});
		},
	});
}

frappe.listview_settings["Ledger Account Mapping"] = {
	add_fields: MAPPING_COLUMNS,
	hide_name_column: true,
	onload(listview) {
		// columns in the order of the spec
		listview.user_settings = listview.user_settings || {};
		listview.user_settings.fields = MAPPING_COLUMNS.map((f) => JSON.stringify([f, "Ledger Account Mapping"]));
		// group delete: accountant and administrator only
		if (!MAPPING_DELETE_ROLES.some((role) => frappe.user.has_role(role))) {
			listview.can_delete = false;
		}
		// create from a tab passes the purpose of the tab to the new record (on_create, BUH-043)
		listview.make_new_doc = () => {
			const purpose = active_purpose(listview);
			frappe.new_doc("Ledger Account Mapping", purpose ? { account_purpose: purpose } : {});
		};
	},
	refresh(listview) {
		render_tabs(listview);
	},
};
