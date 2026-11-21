// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.provide("hivefirm.tax_xml_export");

const init_tax_xml_export = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Експорт регламентованої звітності в XML"),
		single_column: true,
	});
	page.set_primary_action(__("Сформувати XML"), () => {
		frappe.msgprint(__("Формування XML для вибраного документа"));
	});
	page.add_inner_button(__("Експорт XML"), () => {
		frappe.msgprint(__("Експорт XML завершено"));
	});
	const $body = $(page.body).addClass("hf-tax-xml-export");
	$body.html(`
		<div style="padding: 15px;">
			<div class="row">
				<div class="col-sm-6 form-group">
					<label class="control-label">${__("Об'єкт")}</label>
					<div data-fieldname="source_document" class="form-control-static">${__("Регламентований звіт")}</div>
				</div>
				<div class="col-sm-6 form-group">
					<label class="control-label">${__("Дата заповнення")}</label>
					<div data-fieldname="fill_date" class="form-control-static">${frappe.datetime ? frappe.datetime.nowdate() : ""}</div>
				</div>
			</div>
			<div class="margin-top" style="margin-top: 15px;">
				<button class="btn btn-primary hf-btn-generate-xml">${__("Сформувати XML")}</button>
			</div>
		</div>
	`);
};

frappe.pages["tax-xml-export"] = frappe.pages["tax-xml-export"] || {};
frappe.pages["tax-xml-export"].on_page_load = init_tax_xml_export;
frappe.pages["tax_xml_export"] = frappe.pages["tax_xml_export"] || {};
frappe.pages["tax_xml_export"].on_page_load = init_tax_xml_export;
