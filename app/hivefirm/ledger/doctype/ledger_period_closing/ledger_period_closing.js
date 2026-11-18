// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-110: visibility, availability and colour of the Ledger Period Closing header fields.
// Source: docs/бухоблік/закриття-періоду.md (Поведінка полів › Шапка).
const CLOSING_STATE_COLORS = { done: "green", warning: "orange", error: "red", pending: "gray", skipped: "gray" };
const CLOSING_STATE_LABELS = {
	done: __("Виконано"),
	warning: __("Виконано з попередженнями"),
	error: __("Помилка"),
	pending: __("Не виконано"),
	skipped: __("Не потрібен"),
};

frappe.ui.form.on("Ledger Period Closing", {
	setup(frm) {
		frm.set_query("responsible", () => {
			const filters = { state: ["!=", "dismissed"], deletion_mark: 0 };
			if (frm.doc.organization) filters.organization = frm.doc.organization;
			return { filters };
		});
	},
	refresh(frm) {
		const posted = frm.doc.docstatus === 1;
		["organization", "period"].forEach((field) => frm.set_df_property(field, "read_only", posted ? 1 : 0));
		["posting_date", "posting_time", "closing_state", "owner"].forEach((field) =>
			frm.set_df_property(field, "read_only", 1)
		);
		// the comment stays editable in any state
		frm.set_df_property("comment", "read_only", 0);
		frappe.db.count("Organization", { deletion_mark: 0 }).then((count) => {
			frm.toggle_display("organization", count > 1);
		});
		frm.trigger("set_period_limit");
		const state = frm.doc.closing_state;
		if (state && !frm.is_new()) {
			frm.page.set_indicator(CLOSING_STATE_LABELS[state] || state, CLOSING_STATE_COLORS[state] || "gray");
		}
	},
	organization(frm) {
		frm.trigger("set_period_limit");
	},
	// the month is not earlier than the month the organization started the ledger
	async set_period_limit(frm) {
		const field = frm.get_field("period");
		if (!field || !field.datepicker || !frm.doc.organization) return;
		const { message } = await frappe.call({
			method: "hivefirm.ledger.doctype.ledger_period_closing.ledger_period_closing_form.min_period",
			args: { organization: frm.doc.organization },
		});
		field.datepicker.update({ minDate: message ? frappe.datetime.str_to_obj(message) : null });
	},
});

frappe.listview_settings["Ledger Period Closing"] = {
	add_fields: ["closing_state"],
	get_indicator(doc) {
		const state = doc.closing_state;
		if (!state) return null;
		return [CLOSING_STATE_LABELS[state] || state, CLOSING_STATE_COLORS[state] || "gray", `closing_state,=,${state}`];
	},
};
