// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.provide("beeone_app.reporting_submission");

const init_reporting_submission = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Подання звітності"),
		single_column: true,
	});
	page.set_primary_action(__("Підписати і надіслати"), () => {
		frappe.msgprint(__("Підписання і надсилання звітності"));
	});
	page.set_secondary_action(__("Оновити квитанції"), () => {
		frappe.msgprint(__("Квитанції оновлено"));
	});
	const $body = $(page.body).addClass("hf-reporting-submission");
	$body.html(`
		<div style="padding: 15px;">
			<div class="row">
				<div class="col-sm-4 form-group">
					<label class="control-label">${__("Організація")}</label>
					<select class="form-control" data-fieldname="organization"></select>
				</div>
				<div class="col-sm-4 form-group">
					<label class="control-label">${__("Вид документів")}</label>
					<select class="form-control" data-fieldname="source_kind">
						<option value="Усе">${__("Усе")}</option>
						<option value="Звіти">${__("Звіти")}</option>
						<option value="Податкові накладні">${__("Податкові накладні")}</option>
						<option value="Розрахунки коригування">${__("Розрахунки коригування")}</option>
					</select>
				</div>
				<div class="col-sm-4 form-group">
					<label class="control-label">${__("Стан для відбору")}</label>
					<select class="form-control" data-fieldname="state_filter">
						<option value="Усі">${__("Усі")}</option>
						<option value="До підписання">${__("До підписання")}</option>
						<option value="Підписано">${__("Підписано")}</option>
						<option value="Надіслано">${__("Надіслано")}</option>
						<option value="Відхилено">${__("Відхилено")}</option>
					</select>
				</div>
			</div>
			<div class="margin-top" style="margin-top: 15px;">
				<button class="btn btn-primary hf-btn-sign-send">${__("Підписати і надіслати")}</button>
				<button class="btn btn-default hf-btn-refresh-receipts">${__("Оновити квитанції")}</button>
			</div>
			<div class="table-responsive margin-top" style="margin-top: 15px;">
				<table class="table table-bordered">
					<thead>
						<tr>
							<th style="width: 40px;"><input type="checkbox" /></th>
							<th>${__("Документ")}</th>
							<th>${__("Вид")}</th>
							<th>${__("Орган подання")}</th>
							<th>${__("Період / дата")}</th>
							<th>${__("Стан")}</th>
							<th>${__("Граничний строк")}</th>
							<th>${__("Файл")}</th>
							<th>${__("Номер ДПС")}</th>
							<th>${__("Повідомлення")}</th>
						</tr>
					</thead>
					<tbody>
						<tr>
							<td colspan="10" class="text-center text-muted">${__("Немає документів до подання")}</td>
						</tr>
					</tbody>
				</table>
			</div>
		</div>
	`);
};

frappe.pages["reporting-submission"] = frappe.pages["reporting-submission"] || {};
frappe.pages["reporting-submission"].on_page_load = init_reporting_submission;
frappe.pages["reporting_submission"] = frappe.pages["reporting_submission"] || {};
frappe.pages["reporting_submission"].on_page_load = init_reporting_submission;
