// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

const KVED_LIST = "beeone_app.company.doctype.economic_activity.economic_activity_list";
const KVED_IMPORT = "beeone_app.company.doctype.economic_activity.classifier_import.import_classifier";

frappe.listview_settings["Economic Activity"] = {
	add_fields: ["code", "title", "is_group", "is_active", "parent_kved"],
	hide_name_column: true,
	get_indicator(doc) {
		return doc.is_active ? null : [__("Inactive"), "gray", "is_active,=,0"];
	},
	formatters: {
		code(value, df, doc) {
			return doc.is_active ? value : `<span class="text-muted">${frappe.utils.escape_html(value || "")}</span>`;
		},
	},
	onload(listview) {
		listview.page.add_inner_button(__("Tree"), () => frappe.set_route("Tree", "Economic Activity"));
		frappe.call({
			method: `${KVED_LIST}.import_button_visible`,
			callback: (r) => {
				if (r.message) {
					listview.page.add_inner_button(__("Load Classifier"), () => load_classifier());
				}
			},
		});
	},
};

function load_classifier() {
	const dialog = new frappe.ui.Dialog({
		title: __("Load Classifier"),
		fields: [
			{ fieldname: "file", fieldtype: "Attach", label: __("Classifier file"), reqd: 1 },
			{ fieldname: "replace_edition", fieldtype: "Check", label: __("Replace edition"), default: 1 },
		],
		primary_action_label: __("Load"),
		primary_action(values) {
			frappe.call({
				method: KVED_IMPORT,
				args: { file_url: values.file, replace_edition: values.replace_edition ? 1 : 0 },
				freeze: true,
				callback: () => {
					dialog.hide();
					cur_list && cur_list.refresh();
				},
			});
		},
	});
	dialog.show();
}

// Select form: groups are visible as nodes but cannot be chosen.
frappe.ui.form.on("Economic Activity", {
	setup(frm) {
		frm.set_query("parent_kved", () => ({ filters: { is_group: 1, deletion_mark: 0 } }));
	},
});
