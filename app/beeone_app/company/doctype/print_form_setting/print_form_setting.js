// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Print Form Setting list and form (KOM-176): columns, command «Мої налаштування друку».
var COMPANY_API = "beeone_app.company.api";

window.beeone_app = window.beeone_app || {};

// Own settings: the list of the user, or the record of the document type (created with the defaults on the first call).
beeone_app.open_my_print_settings = function (ref_doctype) {
	if (ref_doctype) {
		frappe.call({
			method: `${COMPANY_API}.open_print_setting`,
			args: { ref_doctype },
			callback: (r) => r.message && frappe.set_route("Form", "Print Form Setting", r.message.name),
		});
		return;
	}
	frappe.call({
		method: `${COMPANY_API}.my_print_settings`,
		callback: (r) => r.message && frappe.set_route("List", "Print Form Setting", { user: frappe.session.user }),
	});
};

frappe.listview_settings["Print Form Setting"] = {
	add_fields: ["user", "ref_doctype", "default_print_format", "copies"],
	hide_name_column: true,
	order_by: "ref_doctype asc",

	onload(listview) {
		listview.page.add_inner_button(__("My Print Settings"), () => beeone_app.open_my_print_settings());
		listview.page.add_inner_button(__("Create for Document Type"), () => {
			frappe.prompt(
				{ fieldname: "ref_doctype", fieldtype: "Link", options: "DocType", label: __("Document Type"), reqd: 1 },
				(values) => beeone_app.open_my_print_settings(values.ref_doctype),
				__("Create for Document Type")
			);
		});
	},
};

frappe.ui.form.on("Print Form Setting", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.user === frappe.session.user) return;
		frm.add_custom_button(__("My Print Settings"), () => beeone_app.open_my_print_settings());
	},
});
