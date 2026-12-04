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

const CLOSING_LIST = "beeone_app.ledger.doctype.ledger_period_closing.ledger_period_closing_list";

function run_closing_command(frm, method) {
	frappe.call({ doc: frm.doc, method, freeze: true, callback: () => frm.reload_doc() });
}

function run_from_step_command(frm) {
	const steps = (frm.doc.steps || []).map((row) => row.step);
	frappe.prompt(
		[{ fieldname: "step", label: __("Крок"), fieldtype: "Select", options: steps.join("\n"), reqd: 1 }],
		(values) => {
			frappe.call({
				doc: frm.doc,
				method: "run_from_step",
				args: { step: values.step },
				freeze: true,
				callback: () => frm.reload_doc(),
			});
		},
		__("Виконати з кроку…")
	);
}

// «Журнал проводок» by the document, «ОСВ за місяць» by the month and the organization
function open_closing_report(frm, kind) {
	frappe.call({ method: `${CLOSING_LIST}.get_command_context`, args: { name: frm.doc.name } }).then((r) => {
		const ctx = r.message[kind];
		if (kind === "journal") {
			frappe.route_options = { registrar_type: frm.doctype, registrar: ctx.registrar };
			frappe.set_route("query-report", "Ledger Journal");
		} else {
			frappe.route_options = { organizations: [ctx.organization], date_from: ctx.from, date_to: ctx.to };
			frappe.set_route("query-report", "Ledger Trial Balance");
		}
	});
}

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
		frm.trigger("add_commands");
		const state = frm.doc.closing_state;
		if (state && !frm.is_new()) {
			frm.page.set_indicator(CLOSING_STATE_LABELS[state] || state, CLOSING_STATE_COLORS[state] || "gray");
		}
	},
	organization(frm) {
		frm.trigger("set_period_limit");
	},
	// BUH-120: commands of the form; the execution and cancelling are for a posted document (the accountant)
	add_commands(frm) {
		if (frm.is_new()) return;
		const group = __("Команди");
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Виконати закриття"), () => run_closing_command(frm, "run_closing"), group);
			frm.add_custom_button(__("Виконати з кроку…"), () => run_from_step_command(frm), group);
			frm.add_custom_button(__("Скасувати закриття"), () => frm.savecancel(), group);
		}
		frm.add_custom_button(__("Журнал проводок"), () => open_closing_report(frm, "journal"), group);
		frm.add_custom_button(__("ОСВ за місяць"), () => open_closing_report(frm, "trial_balance"), group);
	},
	// the month is not earlier than the month the organization started the ledger
	async set_period_limit(frm) {
		const field = frm.get_field("period");
		if (!field || !field.datepicker || !frm.doc.organization) return;
		const { message } = await frappe.call({
			method: "beeone_app.ledger.doctype.ledger_period_closing.ledger_period_closing_form.min_period",
			args: { organization: frm.doc.organization },
		});
		field.datepicker.update({ minDate: message ? frappe.datetime.str_to_obj(message) : null });
	},
});
