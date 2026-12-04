// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Sales Invoice for Payment list (PRD-049): indicator by the calculated status (PRD-046), quick filters
// counterparty, status, responsible and «Лише мої», the command «Створити на підставі» for the selected invoice.
// The status is never stored: the server calculates it from the register for the rows of the page.
frappe.provide("beeone_app.sales");

beeone_app.sales.INVOICE_LIST = "beeone_app.sales.doctype.sales_invoice_for_payment.sales_invoice_for_payment_list";
beeone_app.sales.invoice_statuses = beeone_app.sales.invoice_statuses || {};

frappe.listview_settings["Sales Invoice for Payment"] = {
	add_fields: ["document_amount", "currency", "counterparty", "responsible", "due_date", "docstatus"],
	// newest first: by date, then by time
	order_by: "posting_date desc, posting_time desc",

	get_indicator(doc) {
		const info = beeone_app.sales.invoice_statuses[doc.name];
		if (!info) return [__(doc.docstatus ? "Не оплачений" : "Не проведено"), doc.docstatus ? "gray" : "light-gray"];
		return [__(info.status), info.color, "name,=," + doc.name];
	},

	// the statuses of the shown page are calculated by the server in one call; the page is drawn again once
	refresh(listview) {
		const names = (listview.data || []).map((d) => d.name).filter((n) => !beeone_app.sales.invoice_statuses[n]);
		if (!names.length) return;
		frappe.call({
			method: `${beeone_app.sales.INVOICE_LIST}.get_statuses`,
			args: { names },
			callback(r) {
				Object.assign(beeone_app.sales.invoice_statuses, r.message || {});
				listview.render_list();
			},
		});
	},

	onload(listview) {
		const apply = () => {
			const status = listview.status_filter;
			const mine = listview.only_mine_filter ? 1 : 0;
			if (!status && !mine) return listview.filter_area.remove("name");
			frappe.call({
				method: `${beeone_app.sales.INVOICE_LIST}.get_filter_names`,
				args: { status, only_mine: mine },
				callback(r) {
					const names = r.message || [];
					listview.filter_area.remove("name");
					listview.filter_area.add([["Sales Invoice for Payment", "name", "in", names.length ? names : ["-"]]]);
				},
			});
		};

		["counterparty", "responsible"].forEach((fieldname) => {
			const df = frappe.meta.get_docfield("Sales Invoice for Payment", fieldname);
			listview.page.add_field({
				fieldname,
				label: __(df.label),
				fieldtype: "Link",
				options: df.options,
				change() {
					const value = this.get_value();
					listview.filter_area.remove(fieldname);
					if (value) listview.filter_area.add([["Sales Invoice for Payment", fieldname, "=", value]]);
				},
			});
		});

		frappe.call({
			method: `${beeone_app.sales.INVOICE_LIST}.get_list_settings`,
			callback(r) {
				const statuses = ((r.message || {}).statuses || []).map((s) => s.name);
				listview.page.add_field({
					fieldname: "payment_status",
					label: __("Статус"),
					fieldtype: "Select",
					options: [""].concat(statuses).join("\n"),
					change() {
						listview.status_filter = this.get_value();
						apply();
					},
				});
			},
		});

		listview.page.add_field({
			fieldname: "only_mine",
			label: __("Лише мої"),
			fieldtype: "Check",
			change() {
				listview.only_mine_filter = this.get_value();
				apply();
			},
		});

		// «Створити на підставі» for the selected invoice: the commands of the registry `basis_map` (PRD-047)
		listview.page.add_actions_menu_item(__("Створити на підставі"), () => {
			const selected = listview.get_checked_items();
			if (selected.length !== 1) {
				frappe.msgprint(__("Виберіть один рахунок"));
				return;
			}
			frappe.model.with_doc("Sales Invoice for Payment", selected[0].name).then(() => {
				const frm = {
					doctype: "Sales Invoice for Payment",
					doc: frappe.get_doc("Sales Invoice for Payment", selected[0].name),
					is_new: () => false,
					is_dirty: () => false,
				};
				const entries = beeone.basis.entries(frm);
				if (!entries.length) {
					frappe.msgprint(__("Немає доступних дій на підставі"));
					return;
				}
				const dialog = new frappe.ui.Dialog({
					title: __("Створити на підставі"),
					fields: [{
						fieldname: "entry", fieldtype: "Select", label: __("Документ"), reqd: 1,
						options: entries.map((e) => __(e.label)).join("\n"),
					}],
					primary_action_label: __("Створити"),
					primary_action(values) {
						dialog.hide();
						beeone.basis.create(frm, entries.find((e) => __(e.label) === values.entry));
					},
				});
				dialog.show();
			});
		});
	},
};
