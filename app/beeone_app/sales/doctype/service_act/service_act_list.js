// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Service Act (PRD-099): list indicator by the calculated status («Не проведено», «Проведено», «Оплачено»,
// «Не оплачено», «Скасовано»), quick filters, and the form commands «Підбір» / «Заповнити за замовленням».
// The statuses come from `get_list_data` of the server; the same file is loaded on the form (hooks: doctype_js).
// Save, Post, Post and close, Print, Create on the basis, Subordination and Document movements are platform commands.
frappe.provide("beeone_app.sales");

beeone_app.sales.SERVICE_ACT_LIST = "beeone_app.sales.doctype.service_act.service_act_list";

frappe.listview_settings["Service Act"] = {
	add_fields: ["status", "status_color", "docstatus", "document_amount", "customer_order", "responsible", "counterparty"],

	get_indicator(doc) {
		const colors = { "Не проведено": "gray", "Проведено": "blue", "Оплачено": "green", "Не оплачено": "orange", "Скасовано": "red" };
		const status = doc.docstatus === 2 ? "Скасовано" : doc.docstatus === 0 ? "Не проведено" : (beeone_app.sales.service_act_statuses || {})[doc.name] || "Проведено";
		return [__(status), colors[status], "docstatus,=," + doc.docstatus];
	},

	onload(listview) {
		listview.page.add_inner_button(__("Лише мої"), () => {
			listview.filter_area.remove("owner");
			listview.filter_area.add([["Service Act", "owner", "=", frappe.session.user]]);
		});
		listview.page.add_inner_button(__("Усі акти"), () => listview.filter_area.remove("owner"));

		listview.page.add_field({
			fieldname: "counterparty",
			label: __("Контрагент"),
			fieldtype: "Link",
			options: "Counterparty",
			change() {
				const value = this.get_value();
				listview.filter_area.remove("counterparty");
				if (value) listview.filter_area.add([["Service Act", "counterparty", "=", value]]);
			},
		});
	},

	// one request per page: the payment labels of the posted acts of the page
	refresh(listview) {
		const names = (listview.data || []).filter((d) => d.docstatus === 1).map((d) => d.name);
		if (!names.length) return;
		frappe.call({
			method: `${beeone_app.sales.SERVICE_ACT_LIST}.get_list_data`,
			args: { filters: { name: ["in", names] }, limit: names.length },
			callback(r) {
				const map = {};
				((r.message || {}).data || []).forEach((d) => (map[d.name] = d.status));
				const changed = names.some((n) => (beeone_app.sales.service_act_statuses || {})[n] !== map[n]);
				beeone_app.sales.service_act_statuses = Object.assign(beeone_app.sales.service_act_statuses || {}, map);
				if (changed) listview.render_list && listview.render_list();
			},
		});
	},
};

frappe.ui.form.on("Service Act", {
	refresh(frm) {
		if (frm.doc.docstatus !== 0) return;
		frm.add_custom_button(__("Підбір"), () => beeone_app.sales.service_act_pick(frm), __("Actions"));
		frm.add_custom_button(__("Заповнити за замовленням"), () => beeone_app.sales.service_act_fill_by_order(frm), __("Actions"));
	},
});

// «Заповнити за замовленням»: the server fills the rows as `fill_from_order` (PRD-097); the form takes the result
beeone_app.sales.service_act_fill_by_order = function (frm) {
	if (!frm.doc.customer_order) {
		frappe.msgprint(__("Вкажіть замовлення покупця"));
		return;
	}
	frappe.call({
		method: `${beeone_app.sales.SERVICE_ACT_LIST}.fill_by_order`,
		args: { doc: frm.doc, order: frm.doc.customer_order },
		callback(r) {
			if (!r.message) return;
			const fields = ["services", "document_amount", "vat_amount", "discount_amount", "period_from", "period_to", "responsible", "business_line", "currency", "exchange_rate", "exchange_multiplicity", "contract", "price_type", "department", "vat_taxation", "amount_includes_vat", "discount_type"];
			fields.forEach((fieldname) => {
				if (r.message[fieldname] !== undefined) frm.doc[fieldname] = r.message[fieldname];
			});
			frm.dirty();
			frm.refresh_fields();
		},
	});
};

// «Підбір»: services and works of the catalogue are added as rows; a price and a VAT rate are set by the row handlers
beeone_app.sales.service_act_pick = function (frm) {
	new frappe.ui.form.MultiSelectDialog({
		doctype: "Item",
		target: frm,
		add_filters_group: 1,
		get_query() {
			return { filters: { item_type: ["in", ["service", "work"]] } };
		},
		action(selections) {
			(selections || []).forEach((item) => {
				const row = frm.add_child("services");
				frappe.model.set_value(row.doctype, row.name, "item", item);
			});
			frm.refresh_field("services");
			cur_dialog && cur_dialog.hide();
		},
	});
};
