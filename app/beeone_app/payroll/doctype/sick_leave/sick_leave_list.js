// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Імпорт ЕЛН з ПФУ» (T-2594, docs/зарплата/лікарняний.md): export.xml of the PFU portal → draft sick leaves.
frappe.listview_settings["Sick Leave"] = {
	onload(listview) {
		listview.page.add_inner_button(__("Імпорт ЕЛН з ПФУ"), () => {
			frappe.prompt([{
				fieldname: "organization", fieldtype: "Link", options: "Organization", label: __("Organization"), reqd: 1,
				default: frappe.defaults.get_user_default("organization"),
			}], (values) => new frappe.ui.FileUploader({
				make_attachments_public: false,
				restrictions: { allowed_file_types: [".xml", ".json"] },
				on_success(file) {
					frappe.call({
						method: "beeone_app.payroll.pfu_eln.import_eln",
						args: { organization: values.organization, file_url: file.file_url }, freeze: true,
						callback(r) {
							if (!r.message) return;
							const lines = [__("Створено лікарняних: {0}", [r.message.created.length])];
							r.message.skipped.forEach((row) => lines.push(`${frappe.utils.escape_html(row.certificate)}: ${frappe.utils.escape_html(row.reason)}`));
							frappe.msgprint(lines.join("<br>"), __("Імпорт ЕЛН з ПФУ"));
							listview.refresh();
						},
					});
				},
			}), __("Імпорт ЕЛН з ПФУ"));
		});
	},
};
