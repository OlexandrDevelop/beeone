// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// T-2760: the invoice keeps the goods in «Товари» and the services in «Послуги», as 1С (the tabs «Товари (N)» /
// «Послуги (N)» come from the labels of the tables). «Підбір» over «Послуги» as over «Товари»: the picker puts each
// item into its own table (inventory/picker.py).
frappe.ui.form.on("Sales Invoice for Payment", {
	refresh(frm) {
		const services = frm.fields_dict.services && frm.fields_dict.services.grid;
		if (!services || !window.beeone_app || !beeone_app.picker) return;
		const pick = __("Підбір");
		if (frm.doc.docstatus !== 0) services.custom_buttons[pick] && services.custom_buttons[pick].addClass("hidden");
		else if (!services.custom_buttons[pick]) services.add_custom_button(pick, () => beeone_app.picker.open(frm));
		else services.custom_buttons[pick].removeClass("hidden");
	},
});
