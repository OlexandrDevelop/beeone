// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Organization form (KOM-068): commands «Банківські рахунки», «Каси»; embedded lists of accounting policy
// records and responsible persons.
const ORGANIZATION = "beeone_app.company.doctype.organization.organization";

// rows: [{name, ...fields}] → `label(row)`; `current` marks the row in force today; «Додати» opens a new record of
// the organization
function render_related(frm, fieldname, doctype, fields, label, current) {
	const wrapper = frm.fields_dict[fieldname] && frm.fields_dict[fieldname].$wrapper;
	if (!wrapper) return;
	if (frm.is_new()) return wrapper.html("");
	frappe.db
		.get_list(doctype, { filters: { organization: frm.doc.name }, fields: ["name", ...fields], order_by: "valid_from desc, creation desc", limit: 50 })
		.then((rows) => {
			const today = frappe.datetime.get_today();
			const in_force = current ? rows.find((r) => !r.valid_from || r.valid_from <= today) : null;
			const items = rows.map(
				(r) =>
					`<li style="margin-bottom: 4px;"><a href="${frappe.utils.get_form_link(doctype, r.name)}">${frappe.utils.escape_html(label(r))}</a>${
						r === in_force ? ` <span class="indicator-pill green" style="margin-left: 6px;">${__("діє зараз")}</span>` : ""}</li>`
			);
			wrapper.html(`<ul class="list-unstyled">${items.join("") || `<li class="text-muted">${__("Записів немає")}</li>`}</ul>
				<button class="btn btn-default btn-xs">${__("Додати")}</button>`);
			wrapper.find("button").on("click", () => frappe.new_doc(doctype, { organization: frm.doc.name }));
		});
}

const since = (date) => (date ? __("з {0}", [frappe.datetime.str_to_user(date)]) : "");
const option_label = (doctype, fieldname, value) => (value ? __(value, null, doctype) : "");

function policy_label(r) {
	const parts = [option_label("Accounting Policy", "tax_system", r.tax_system) || __("система оподаткування не вказана")];
	parts.push(r.vat_payer ? __("платник ПДВ") : __("не платник ПДВ"));
	if (r.cost_method) parts.push(__("собівартість: {0}", [option_label("Accounting Policy", "cost_method", r.cost_method)]));
	return `${since(r.valid_from)} — ${parts.join(", ")}`;
}

function responsible_label(r) {
	if (r.title) return r.title;
	const kind = option_label("Responsible Person", "responsible_kind", r.responsible_kind);
	return [kind && `${kind}:`, r.person_name || r.employee, r.position_name && `(${r.position_name})`, since(r.valid_from)]
		.filter(Boolean).join(" ");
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
				__("Open", null, "company")
			);
			frm.add_custom_button(
				__("Cash Boxes"),
				() => {
					frappe.route_options = { organization: frm.doc.name };
					frappe.set_route("List", "Cash Box");
				},
				__("Open", null, "company")
			);
		}
		render_related(frm, "policy_list", "Accounting Policy", ["valid_from", "tax_system", "vat_payer", "cost_method"], policy_label, true);
		render_related(frm, "responsible_list", "Responsible Person",
			["valid_from", "title", "responsible_kind", "person_name", "employee", "position_name"], responsible_label, false);
	},
});
