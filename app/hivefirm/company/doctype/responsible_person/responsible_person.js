// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Форма елемента (KOM-156): група «Призначення» (Організація, Вид, Діє з), група «Особа» (Співробітник, ПІБ, Посада),
// Коментар; підказка в підвалі «Запис діє з {дата} до наступного призначення цього виду».
const RESPONSIBLE_API = "hivefirm.company.responsible";

frappe.ui.form.on("Responsible Person", {
	refresh(frm) {
		frm.trigger("show_footer_hint");
	},

	valid_from(frm) {
		frm.trigger("show_footer_hint");
	},

	show_footer_hint(frm) {
		const wrapper = frm.layout && frm.layout.wrapper;
		if (!wrapper) {
			return;
		}
		wrapper.find(".hivefirm-footer-hint").remove();
		if (!frm.doc.valid_from) {
			return;
		}
		frappe.call({
			method: `${RESPONSIBLE_API}.footer_hint`,
			args: { valid_from: frm.doc.valid_from },
			callback: (r) => {
				wrapper.find(".hivefirm-footer-hint").remove();
				if (r.message) {
					$('<div class="hivefirm-footer-hint text-muted small"></div>').text(r.message).appendTo(wrapper);
				}
			},
		});
	},
});
