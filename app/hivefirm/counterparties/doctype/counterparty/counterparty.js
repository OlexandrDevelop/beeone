// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма елемента контрагента (KNT-050): шапка — найменування, вид, ознаки.
// Вкладки (Основне, Договори, Контактні особи, Банківські рахунки, Додатково) — розмітка доктайпу.
// Кнопки: «Записати і закрити», «Досьє», «Створити на підставі», «Створити договір».
// Lists of the tabs «Договори», «Контактні особи», «Банківські рахунки»: records of the counterparty with links.
function render_related(frm, fieldname, doctype, fields, title_field, filters) {
	const wrapper = frm.fields_dict[fieldname] && frm.fields_dict[fieldname].$wrapper;
	if (!wrapper) return;
	if (frm.is_new()) return wrapper.html("");
	frappe.db.get_list(doctype, { filters, fields, order_by: "creation asc", limit: 100 }).then((rows) => {
		const items = rows.map((r) => {
			const title = frappe.utils.escape_html(r[title_field] || r.name);
			const main = frm.doc.main_contract === r.name && doctype === "Counterparty Contract" ? ` <b>(${__("Main")})</b>` : "";
			return `<li><a href="${frappe.utils.get_form_link(doctype, r.name)}">${title}</a>${main}</li>`;
		});
		wrapper.html(`<ul class="list-unstyled">${items.join("")}</ul>`);
	});
}

// The label of `edrpou` follows the kind (docs/контрагенти/контрагенти.md): «Код ЄДРПОУ» for a legal entity, «РНОКПП» for the rest.
function set_code_label(frm) {
	const label = frm.doc.counterparty_kind === "legal_entity" ? __("Код ЄДРПОУ") : __("РНОКПП");
	frm.set_df_property("edrpou", "label", label);
}

// The command bar of the platform form shows the commands of the catalog from beeone.form.COMMANDS (custom buttons of a catalog
// stay in the hidden toolbar): «Досьє» and «Створити договір» (docs/контрагенти/контрагенти.md, «Форма елемента»).
frappe.provide("beeone.form");
beeone.form.COMMANDS = beeone.form.COMMANDS || {};
beeone.form.COMMANDS.Counterparty = [
	{
		name: "dossier",
		label: __("Dossier"),
		icon: "list",
		show: (frm) => !frm.is_new() && !frm.doc.is_group,
		run: (frm) => frappe.set_route("query-report", "Counterparty Dossier", { counterparty: frm.doc.name }),
	},
	{
		name: "create_contract",
		label: __("Create Contract"),
		icon: "file-plus",
		show: (frm) => !frm.is_new() && !frm.doc.is_group,
		run: (frm) => frappe.new_doc("Counterparty Contract", { counterparty: frm.doc.name }),
	},
];

frappe.ui.form.on("Counterparty", {
	counterparty_kind(frm) {
		set_code_label(frm);
	},

	setup(frm) {
		// docs/контрагенти/контрагенти.md, «Форми»: these fields stay above the five tabs.
		const spec = beeone.form.auto_spec(frm.doctype);
		spec.header_fields = ["counterparty_name", "counterparty_kind", "is_customer", "is_supplier", "is_other_party"];
		beeone.form.LAYOUTS[frm.doctype] = spec;
		// Для групи — не вона сама; лише групи без позначки на видалення.
		frm.set_query("parent_counterparty", () => ({
			filters: { is_group: 1, deletion_mark: 0, name: ["!=", frm.doc.name || ""] },
		}));
		frm.set_query("main_contract", () => ({ filters: { counterparty: frm.doc.name, deletion_mark: 0 } }));
		frm.set_query("main_bank_account", () => ({ filters: { owner_type: "counterparty", owner: frm.doc.name, deletion_mark: 0 } }));
	},

	refresh(frm) {
		set_code_label(frm);
		// the code is always shown, read-only (docs/контрагенти/контрагенти.md); the platform form hides the catalog code
		frm.toggle_display("code", true);
		const own = { counterparty: frm.doc.name, deletion_mark: 0 };
		render_related(frm, "contracts_html", "Counterparty Contract", ["name", "contract_name"], "contract_name", own);
		render_related(frm, "contacts_html", "Contact Person", ["name", "contact_name"], "contact_name", own);
		render_related(frm, "accounts_html", "Bank Account", ["name"], "name", { owner_type: "counterparty", owner: frm.doc.name, deletion_mark: 0 });
		if (frm.is_new() || frm.doc.is_group) {
			return;
		}
		frm.add_custom_button(__("Dossier"), () =>
			frappe.set_route("query-report", "Counterparty Dossier", { counterparty: frm.doc.name })
		);
		frm.add_custom_button(__("Create Contract"), () =>
			frappe.new_doc("Counterparty Contract", { counterparty: frm.doc.name })
		);
		[
			["Customer Order", "Customer Order"],
			["Sales Invoice for Payment", "Invoice for Payment"],
			["Supplier Order", "Supplier Order"],
			["CRM Event", "Event"],
			["Cash Receipt", "Cash Receipt"],
		].forEach(([doctype, label]) => {
			frm.add_custom_button(
				__(label),
				() => frappe.new_doc(doctype, { counterparty: frm.doc.name }),
				__("Create Based On")
			);
		});
	},
});
