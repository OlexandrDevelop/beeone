// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// POS Shift list (ROZ-058): date, register, cashier, state, sold (cash + card), difference;
// filters by register, state and period; quick filter «Open» (open, closing, close_error).
// Row-level access (organization, a cashier sees the shifts of their registers) is server-side.
const SHIFT_COLORS = { open: "green", closing: "orange", close_error: "red", closed: "gray" };
const OPEN_STATES = ["open", "closing", "close_error"];
const LIST_COLUMNS = ["posting_date", "pos_register", "cashier", "shift_state", "sell_cash", "cash_difference"];

frappe.listview_settings["POS Shift"] = {
	add_fields: ["posting_date", "pos_register", "cashier", "shift_state", "sell_cash", "sell_card", "cash_difference"],
	order_by: "posting_date desc, posting_time desc",

	get_indicator(doc) {
		const state = doc.shift_state;
		return [__(frappe.utils.to_title_case((state || "").replace(/_/g, " "))), SHIFT_COLORS[state] || "gray", `shift_state,=,${state}`];
	},

	formatters: {
		// «Sold» = cash + card sales
		sell_cash(value, df, doc) {
			const total = flt(doc.sell_cash) + flt(doc.sell_card);
			return `<span class="text-right">${format_currency(total)}</span>`;
		},
		// a non-zero difference is red
		cash_difference(value) {
			const text = format_currency(value || 0);
			return flt(value) ? `<span class="text-danger">${text}</span>` : text;
		},
	},

	onload(listview) {
		// the six columns in the given order; the sell_cash column shows the sum
		frappe.meta.get_docfields("POS Shift").forEach((df) => {
			df.in_list_view = LIST_COLUMNS.includes(df.fieldname) ? 1 : 0;
			if (df.fieldname === "sell_cash") df.label = __("Sold");
			// filters: register, state (period is the date filter)
			if (["pos_register", "shift_state", "posting_date"].includes(df.fieldname)) df.in_standard_filter = 1;
		});
		listview.page.add_inner_button(__("Open Shifts"), () => {
			listview.filter_area
				.clear()
				.then(() => listview.filter_area.add([["POS Shift", "shift_state", "in", OPEN_STATES]]));
		}, __("Quick Filters"));
	},
};
