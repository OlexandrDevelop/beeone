// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.ui.form.on("Counterparty Segment", {
	refresh(frm) {
		frm.toggle_display("conditions", frm.doc.segment_kind === "dynamic");
		frm.toggle_display("last_refresh", frm.doc.segment_kind !== "static");
		if (frm.is_new() || !frm.perm[0] || !frm.perm[0].write) {
			add_mailing_button(frm);
			return;
		}
		const group = __("Склад");
		if (frm.doc.segment_kind === "dynamic") {
			frm.add_custom_button(__("Оновити склад"), () => call(frm, "refresh_segment_api"), group);
		} else {
			frm.add_custom_button(__("Підбір"), () => pick(frm), group);
			frm.add_custom_button(
				__("Очистити"),
				() => frappe.confirm(__("Очистити склад сегмента?"), () => call(frm, "clear_segment_api")),
				group
			);
		}
		add_mailing_button(frm);
	},

	segment_kind(frm) {
		frm.trigger("refresh");
	},
});

function call(frm, method) {
	frappe.call({
		method: "beeone_app.counterparties.api." + method,
		args: { segment: frm.doc.name },
		freeze: true,
		callback() {
			frm.reload_doc();
		},
	});
}

// Підбір зі списку контрагентів: відбір за видом, групою, відповідальним.
function pick(frm) {
	frappe.prompt(
		[
			{ fieldname: "parent_counterparty", fieldtype: "Link", options: "Counterparty", label: __("Група контрагентів") },
			{ fieldname: "responsible", fieldtype: "Link", options: "Employee", label: __("Відповідальний") },
		],
		(values) => {
			const filters = {};
			Object.keys(values).forEach((key) => values[key] && (filters[key] = values[key]));
			frappe.call({
				method: "beeone_app.counterparties.doctype.counterparty_segment.counterparty_segment_form.segment_pick",
				args: { segment: frm.doc.name, filters },
				freeze: true,
				callback(r) {
					frappe.show_alert({ message: __("Додано контрагентів: {0}", [r.message || 0]), indicator: "green" });
					frm.reload_doc();
				},
			});
		},
		__("Підбір контрагентів")
	);
}

// Команда «Розсилка по сегменту»: створює документ розсилки (його реєструє задача crm).
function add_mailing_button(frm) {
	if (frm.is_new() || !frappe.model.can_create("Campaign Mailing")) {
		return;
	}
	frm.add_custom_button(__("Розсилка по сегменту"), () =>
		frappe.new_doc("Campaign Mailing", { audience_kind: "segment", segment: frm.doc.name })
	);
}
