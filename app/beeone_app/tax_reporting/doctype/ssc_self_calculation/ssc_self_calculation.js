// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// T-2883: «Розрахунок ЄСВ ФОП за себе» — the organization is limited to sole proprietors, the bases of the months are
// editable for «Обрана база» only, the overdue payment deadline is red, the command «Заповнити» recounts the months.
frappe.ui.form.on("SSC Self Calculation", {
	setup(frm) {
		frm.set_query("organization", () => ({ filters: { legal_entity_kind: "individual_entrepreneur" } }));
	},
	refresh(frm) {
		frm.trigger("toggle_bases");
		const overdue = frm.doc.payment_deadline && frm.doc.due_amount > 0 && frm.doc.payment_deadline < frappe.datetime.get_today();
		frm.get_field("payment_deadline").$wrapper.find(".control-value, .like-disabled-input").css("color", overdue ? "red" : "");
		if (frm.doc.docstatus === 0 && !frm.is_new()) {
			frm.add_custom_button(__("Заповнити"), () => {
				frm.trigger("base_kind");
			});
		}
	},
	base_kind(frm) {
		frm.trigger("toggle_bases");
	},
	toggle_bases(frm) {
		frm.fields_dict.months.grid.update_docfield_property("base", "read_only", frm.doc.base_kind === "chosen" ? 0 : 1);
		frm.fields_dict.months.grid.refresh();
	},
});
