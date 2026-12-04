// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Hire Transfer Dismissal list (ZAR-029): number, date, operation kind, organization, employees (≤ 3 + «…»);
// filters by operation kind, organization, period and employee; indicator «Проведено / Чернетка».
const HTD_LIST = "beeone_app.payroll.doctype.hire_transfer_dismissal.hire_transfer_dismissal_list";

frappe.listview_settings["Hire Transfer Dismissal"] = {
	add_fields: ["posting_date", "operation_kind", "organization", "docstatus"],
	hide_name_column: false,
	order_by: "posting_date desc, posting_time desc, creation desc",
	get_indicator(doc) {
		return doc.docstatus === 1
			? [__("Проведено"), "green", "docstatus,=,1"]
			: [__("Чернетка"), "orange", "docstatus,=,0"];
	},
	onload(listview) {
		["operation_kind", "organization"].forEach((fieldname) => {
			const field = frappe.meta.get_docfield("Hire Transfer Dismissal", fieldname);
			if (field) field.in_standard_filter = 1;
		});

		// period
		listview.page.add_field({
			fieldname: "posting_date_range",
			label: __("Період"),
			fieldtype: "DateRange",
			change() {
				const value = this.get_value();
				listview.filter_area.remove("posting_date");
				if (value && value.length === 2) {
					listview.filter_area.add([["Hire Transfer Dismissal", "posting_date", "between", value]]);
				}
			},
		});

		// employee: documents that have the employee in the table
		listview.page.add_field({
			fieldname: "employee_filter",
			label: __("Співробітник"),
			fieldtype: "Link",
			options: "Employee",
			change() {
				const employee = this.get_value();
				listview.filter_area.remove("name");
				if (!employee) return;
				frappe
					.call({ method: `${HTD_LIST}.documents_with_employee`, args: { employee } })
					.then((r) => {
						const names = r.message || [];
						listview.filter_area.add([
							["Hire Transfer Dismissal", "name", "in", names.length ? names : [""]],
						]);
					});
			},
		});
	},
	// the «Співробітники» column is filled after the page is drawn
	refresh(listview) {
		const names = listview.data.map((d) => d.name);
		if (!names.length) return;
		frappe
			.call({ method: `${HTD_LIST}.get_employee_summaries`, args: { names } })
			.then((r) => {
				const summaries = r.message || {};
				listview.$result.find(".list-row-container").each(function () {
					const name = $(this).find("[data-name]").first().attr("data-name");
					const text = summaries[name];
					if (text === undefined) return;
					let cell = $(this).find(".htd-employees");
					if (!cell.length) {
						cell = $('<span class="htd-employees text-muted ellipsis"></span>');
						$(this).find(".list-row-col").last().after(cell);
					}
					cell.text(text);
				});
			});
	},
};
