// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Card Payment list (GRO-226): columns date, number, operation kind, acquiring contract, counterparty, amount and the
// credited status (computed on the server from «Розрахунки з еквайрерами», GRO-224, never stored); filters period,
// acquiring contract and operation kind. There are no print formats (the slip is printed by the terminal): no «Print» menu.
frappe.listview_settings["Card Payment"] = {
	add_fields: [
		"posting_date",
		"posting_time",
		"operation_kind",
		"acquiring_terminal",
		"counterparty",
		"document_amount",
		"currency",
		"docstatus",
		"deletion_mark",
	],
	order_by: "posting_date desc, posting_time desc, name desc",
	hf_credited: {},

	onload(listview) {
		listview.page.add_field({
			fieldname: "period",
			fieldtype: "DateRange",
			label: __("Period"),
			change() {
				const value = this.get_value();
				listview.filter_area.remove("posting_date");
				if (value && value[0] && value[1]) {
					listview.filter_area.add([["Card Payment", "posting_date", "between", [value[0], value[1]]]]);
				}
			},
		});
		// the filters acquiring contract and operation kind are standard filters of the fields
		listview.page.menu?.find('[data-label="Print"], [data-label="' + __("Print") + '"]').parent().remove();
	},

	refresh(listview) {
		const names = (listview.data || []).filter((d) => d.docstatus === 1).map((d) => d.name);
		if (!names.length) return;
		frappe
			.call({
				method: "beeone_app.money.doctype.card_payment.card_payment.credited_flags",
				args: { names },
			})
			.then((r) => {
				frappe.listview_settings["Card Payment"].hf_credited = r.message || {};
				listview.render_list?.();
			});
	},

	get_indicator(doc) {
		if (doc.deletion_mark) return [__("Marked for deletion"), "red", "deletion_mark,=,1"];
		if (doc.docstatus === 2) return [__("Cancelled"), "red", "docstatus,=,2"];
		if (doc.docstatus === 1) {
			if (frappe.listview_settings["Card Payment"].hf_credited[doc.name]) {
				return [__("Зараховано"), "green", "docstatus,=,1"];
			}
			return [__("Posted"), "blue", "docstatus,=,1"];
		}
		return [__("Not posted"), "gray", "docstatus,=,0"];
	},

	formatters: {
		document_amount(value) {
			return format_currency(value || 0);
		},
	},
};
