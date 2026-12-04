// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// POS Shift form (ROZ-058): the header is server-side (pos_shift_form.py, driven by beeone_forms.js).
// Client only: the commands by state — X-report, Close Shift, Retry Close, Create Cash Movement — and the «Reports» block.
const SHIFT_SERVICE = "beeone_app.retail.shift_service";

function run_shift_command(frm, method, args) {
	frappe.call({
		method: `${SHIFT_SERVICE}.${method}`,
		args: Object.assign({ shift: frm.doc.name }, args || {}),
		freeze: true,
		callback: () => frm.reload_doc(),
		error: () => frm.reload_doc(),
	});
}

function close_shift(frm) {
	frappe.prompt(
		{ fieldname: "counted_cash", fieldtype: "Currency", label: __("Counted Cash"), reqd: 1, default: frm.doc.expected_cash },
		(values) => run_shift_command(frm, "close_shift", { counted_cash: values.counted_cash }),
		__("Close Shift")
	);
}

frappe.ui.form.on("POS Shift", {
	refresh(frm) {
		frm.set_df_property("retail_report", "hidden", frm.doc.shift_state === "closed" ? 0 : 1);
		// a non-zero difference is red
		frm.get_field("cash_difference").$wrapper.find(".control-value, input").toggleClass("text-danger", !!frm.doc.cash_difference);
		if (frm.is_new() || frm.doc.deletion_mark) return;

		const state = frm.doc.shift_state;
		if (state === "open") {
			frm.add_custom_button(__("X Report"), () => run_shift_command(frm, "x_report"), __("Reports"));
			frm.add_custom_button(__("Close Shift"), () => close_shift(frm));
			frm.add_custom_button(__("Create Cash Movement"), () => {
				frappe.model.open_mapped_doc({
					method: "beeone_app.retail.basis.make_cash_movement_from_shift",
					frm,
				});
			});
		} else if (state === "closing" || state === "close_error") {
			frm.add_custom_button(__("Retry Close"), () => close_shift(frm));
		}
	},
});
