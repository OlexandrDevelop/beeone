// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Organization form (KOM-068): commands «Банківські рахунки», «Каси»; embedded lists of accounting policy
// records and responsible persons.
const ORGANIZATION = "hivefirm.company.doctype.organization.organization";

function render_related(frm, fieldname, doctype, filters, fields, title_field) {
	const wrapper = frm.fields_dict[fieldname] && frm.fields_dict[fieldname].$wrapper;
	if (!wrapper) return;
	if (frm.is_new()) return wrapper.html("");
	frappe.db.get_list(doctype, { filters, fields, order_by: "creation desc", limit: 50 }).then((rows) => {
		const items = rows.map(
			(r) =>
				`<li><a href="${frappe.utils.get_form_link(doctype, r.name)}">${frappe.utils.escape_html(
					r[title_field] || r.name
				)}</a></li>`
		);
		wrapper.html(`<ul class="list-unstyled">${items.join("")}</ul>`);
	});
}

frappe.ui.form.on("Organization", {
	refresh(frm) {
		if (!frm.is_new()) {
			frm.add_custom_button(
				__("Bank Accounts"),
				() => {
					frappe.route_options = { owner_type: "organization", owner: frm.doc.name };
					frappe.set_route("List", "Bank Account");
				},
				__("Open")
			);
			frm.add_custom_button(
				__("Cash Boxes"),
				() => {
					frappe.route_options = { organization: frm.doc.name };
					frappe.set_route("List", "Cash Box");
				},
				__("Open")
			);
		}
		render_related(frm, "policy_list", "Accounting Policy", { organization: frm.doc.name }, ["name", "valid_from", "tax_system"], "name");
		render_related(frm, "responsible_list", "Responsible Person", { organization: frm.doc.name }, ["name"], "name");
	},
});
