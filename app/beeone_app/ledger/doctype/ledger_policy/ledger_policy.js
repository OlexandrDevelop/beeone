// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-040: visibility and availability of the Ledger Policy fields; the reposting hint after saving.
// Source: docs/бухоблік/параметри-бухобліку.md (Форма запису).
frappe.ui.form.on("Ledger Policy", {
	onload(frm) {
		const ctx = frm.doc.__create_context || {};
		if (frm.is_new() && !frm.doc.organization && ctx.organization) {
			frm.set_value("organization", ctx.organization);
		}
	},
	refresh(frm) {
		frm.trigger("toggle_fields");
		frm.__policy_saved = { is_new: frm.is_new(), period: frm.doc.period };
	},
	ledger_enabled(frm) {
		frm.trigger("toggle_fields");
	},
	async toggle_fields(frm) {
		// the organization is shown when there is more than one in the database
		const count = await frappe.db.count("Organization");
		frm.toggle_display("organization", count > 1);
		// the value follows the kind of the person, the user does not change it
		frm.set_df_property("ledger_enabled", "read_only", 1);
		const enabled = !!frm.doc.ledger_enabled;
		frm.toggle_display("ledger_enabled", true);
		["statement_form", "result_closing_period"].forEach((field) => {
			frm.toggle_enable(field, enabled);
			frm.set_df_property(field, "read_only", enabled ? 0 : 1);
		});
	},
	async after_save(frm) {
		// the hint is shown at the first save of a legal entity policy or when the period was changed
		const before = frm.__policy_saved || {};
		const changed = before.is_new || before.period !== frm.doc.period;
		frm.__policy_saved = { is_new: false, period: frm.doc.period };
		if (!frm.doc.ledger_enabled || !changed) return;
		const { message } = await frappe.call({
			method: "beeone_app.ledger.doctype.ledger_policy.ledger_policy_form.repost_hint",
			args: { doc: frm.doc },
		});
		if (!message) return;
		frappe.confirm(message.text, () => {
			frappe.route_options = {
				organization: message.filters.organization,
				period_from: message.filters.from,
			};
			frappe.set_route("batch_reposting");
		});
	},
});
