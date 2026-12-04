// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Payment Order list (GRO-211): columns date, number, kind, payer (organization / account), receiver (counterparty),
// amount, state; filters by period, account, state; quick filters «Підготовлені», «Передані в банк»; state colors;
// bulk commands «Передати в банк» (only «Підготовлено», the rest is reported) and «Друк реєстру» (GRO-210).
const PATH_PAYMENT_ORDER_LIST = "beeone_app.money.doctype.payment_order.payment_order.";
var STATE_INDICATORS = {
	prepared: [__("Підготовлено"), "gray"],
	sent: [__("Передано в банк"), "blue"],
	paid: [__("Оплачено"), "green"],
	rejected: [__("Відхилено банком"), "red"],
};

frappe.listview_settings["Payment Order"] = {
	add_fields: ["posting_date", "operation_kind", "organization", "bank_account", "counterparty", "document_amount", "currency", "order_state"],
	hide_name_column: false,
	order_by: "posting_date desc, name desc",

	get_indicator(doc) {
		const item = STATE_INDICATORS[doc.order_state];
		return item ? [item[0], item[1], `order_state,=,${doc.order_state}`] : null;
	},

	formatters: {
		operation_kind(value) {
			return frappe.utils.escape_html(value ? __(value) : "");
		},
	},

	onload(listview) {
		listview.page.add_inner_button(__("Підготовлені"), () => {
			listview.filter_area.clear().then(() => listview.filter_area.add([["Payment Order", "order_state", "=", "prepared"]]));
		}, __("Швидкі відбори"));
		listview.page.add_inner_button(__("Передані в банк"), () => {
			listview.filter_area.clear().then(() => listview.filter_area.add([["Payment Order", "order_state", "=", "sent"]]));
		}, __("Швидкі відбори"));

		listview.page.add_action_item(__("Передати в банк"), () => {
			const names = listview.get_checked_items(true);
			if (!names.length) {
				frappe.msgprint(__("Не вибрано жодного доручення"));
				return;
			}
			frappe.call({
				method: PATH_PAYMENT_ORDER_LIST + "send_to_bank_bulk",
				args: { names },
				freeze: true,
				callback(r) {
					const result = r.message || {};
					const skipped = result.skipped || [];
					let message = __("Передано в банк: {0}", [(result.sent || []).length]);
					if (skipped.length) {
						message += "<br>" + __("Пропущено: {0}", [skipped.length]) + "<br>"
							+ skipped.map((s) => frappe.utils.escape_html(`${s.name}: ${s.reason}`)).join("<br>");
					}
					frappe.msgprint({ message, indicator: skipped.length ? "orange" : "green" });
					listview.refresh();
				},
			});
		});

		listview.page.add_action_item(__("Друк реєстру"), () => {
			const names = listview.get_checked_items(true);
			if (!names.length) {
				frappe.msgprint(__("Не вибрано жодного доручення"));
				return;
			}
			frappe.call({
				method: PATH_PAYMENT_ORDER_LIST + "payment_order_register",
				args: { names },
				freeze: true,
				callback(r) {
					const html = (r.message || {}).html || "";
					const w = window.open("");
					if (w) {
						w.document.write(html);
						w.document.close();
					}
				},
			});
		});
	},
};
