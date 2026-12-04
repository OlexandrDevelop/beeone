// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Експорт регламентованої звітності в XML» (docs/звітність/xml-формати.md; T-2549 — was a stub): the object
// (a regulated report, a tax invoice, a tax invoice adjustment) and «Сформувати XML» download its file(s) by the
// generators of the forms (tax_reporting/xml_export.download_xml, vat/integrations/erpn.download_xml).
frappe.provide("beeone_app.tax_xml_export");

beeone_app.tax_xml_export.KINDS = {
	"Regulated Report": "beeone_app.tax_reporting.xml_export.download_xml",
	"Tax Invoice": "beeone_app.vat.integrations.erpn.download_xml",
	"Tax Invoice Adjustment": "beeone_app.vat.integrations.erpn.download_xml",
};

beeone_app.tax_xml_export.url = function (doctype, name) {
	const method = beeone_app.tax_xml_export.KINDS[doctype];
	const args = doctype === "Regulated Report" ? { name } : { doctype, name };
	return `/api/method/${method}?${new URLSearchParams(args)}`;
};

const init_tax_xml_export = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Експорт регламентованої звітності в XML"),
		single_column: true,
	});
	const kind = page.add_field({
		fieldname: "source_doctype",
		label: __("Вид об'єкта"),
		fieldtype: "Select",
		options: Object.keys(beeone_app.tax_xml_export.KINDS).map((value) => ({ value, label: __(value) })),
		default: "Regulated Report",
		change: () => source.df.options !== kind.get_value() && ((source.df.options = kind.get_value()), source.set_value("")),
	});
	const source = page.add_field({
		fieldname: "source_document",
		label: __("Об'єкт"),
		fieldtype: "Link",
		options: "Regulated Report",
		reqd: 1,
		get_query: () => (kind.get_value() === "Regulated Report" ? {} : { filters: { docstatus: 1 } }),
	});
	const generate = () => {
		const name = source.get_value();
		if (!name) return frappe.msgprint(__("Виберіть об'єкт"));
		window.open(beeone_app.tax_xml_export.url(kind.get_value(), name));
	};
	page.set_primary_action(__("Сформувати XML"), generate);
	$(page.body).html(
		`<div class="text-muted" style="padding: 15px;">${__(
			"Файл формується за затвердженою XSD-схемою форми (кодування windows-1251); звіт із додатками вивантажується архівом."
		)}</div>`
	);
	const route = frappe.route_options || {};
	if (route.source_doctype) kind.set_value(route.source_doctype);
	if (route.source_document) source.set_value(route.source_document);
	frappe.route_options = null;
};

frappe.pages["tax-xml-export"] = frappe.pages["tax-xml-export"] || {};
frappe.pages["tax-xml-export"].on_page_load = init_tax_xml_export;
frappe.pages["tax_xml_export"] = frappe.pages["tax_xml_export"] || {};
frappe.pages["tax_xml_export"].on_page_load = init_tax_xml_export;
