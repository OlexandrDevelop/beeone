// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Payment Request list (GRO-240): columns date, number, counterparty, amount, payment date, state, paid;
// filters by period, state, organization; quick filters «Мої заявки» and «На погодженні»;
// state colors: draft gray, pending yellow, approved green, rejected red, paid blue; footer totals by the filter.
const LIST_PATH = "hivefirm.money.list.";
const STATE_INDICATORS = {
	draft: ["Чернетка", "gray"],
	pending: ["На погодженні", "yellow"],
	approved: ["Погоджено", "green"],
	rejected: ["Відхилено", "red"],
	paid: ["Оплачено", "blue"],
};

frappe.listview_settings["Payment Request"] = {
	add_fields: [
		"posting_date", "counterparty", "document_amount", "payment_date", "approval_state", "paid_amount",
		"requester", "organization",
	],
	hide_name_column: false,
	order_by: "posting_date desc, posting_time desc, name desc",

	get_indicator(doc) {
		const [label, color] = STATE_INDICATORS[doc.approval_state] || STATE_INDICATORS.draft;
		return [__(label), color, `approval_state,=,${doc.approval_state || "draft"}`];
	},

	onload(listview) {
		listview.page.add_inner_button(__("My requests"), async () => {
			const employee = await frappe.db.get_value("Employee", { user: frappe.session.user }, "name");
			listview.filter_area.add([[listview.doctype, "requester", "=", employee.message.name || ""]]);
		});
		listview.page.add_inner_button(__("Pending approval"), () => {
			listview.filter_area.add([[listview.doctype, "approval_state", "=", "pending"]]);
		});
	},

	refresh(listview) {
		frappe.xcall(LIST_PATH + "get_payment_request_totals", { filters: listview.get_filters_for_args() }).then((t) => {
			listview.page.set_indicator(
				`${__("Totals")}: ${format_currency(t.document_amount)} / ${format_currency(t.paid_amount)}`,
				"blue"
			);
		});
	},
};
