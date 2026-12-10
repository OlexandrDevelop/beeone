// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// The commands of the express waybill (docs/доставка/експрес-накладна.md, «Команди»). The form never sees the key of the service.
const WAYBILL_API = "beeone_app.delivery.waybill.command";

frappe.ui.form.on("Express Waybill", {
	refresh(frm) {
		if (frm.is_new()) return;
		const run = (command, confirm_text) => {
			const go = () => frappe.call({ method: WAYBILL_API, args: { name: frm.doc.name, command: command }, freeze: true }).then((r) => {
				const m = r.message || {};
				frappe.show_alert({ message: m.message || (m.ok ? __("Виконано") : __("Помилка")), indicator: m.ok ? "green" : "red" });
				frm.reload_doc();
			});
			confirm_text ? frappe.confirm(confirm_text, go) : go();
		};
		const state = frm.doc.state;
		const add = (label, command, confirm_text) => frm.add_custom_button(__(label), () => run(command, confirm_text), __("НП"));
		if (state === "draft") {
			add("Створити в НП", "create");
			add("Скасувати", "cancel_draft");
			add("Розрахувати вартість", "estimate");
		}
		if (state === "created") {
			add("Змінити в НП", "update");
			add("Скасувати в НП", "cancel", __("Скасувати ЕН у Новій Пошті?"));
			add("Розрахувати вартість", "estimate");
		}
		if (["created", "in_transit", "arrived", "received", "refused", "returned"].includes(state)) {
			frm.add_custom_button(__("Друк A4"), () => window.open(`/api/method/beeone_app.delivery.waybill.download_labels?names=${encodeURIComponent(JSON.stringify([frm.doc.name]))}&fmt=a4`), __("НП"));
			frm.add_custom_button(__("Наклейка 100×100"), () => window.open(`/api/method/beeone_app.delivery.waybill.download_labels?names=${encodeURIComponent(JSON.stringify([frm.doc.name]))}&fmt=100x100`), __("НП"));
			add("Оновити статус", "refresh");
		}
		if (["refused", "arrived"].includes(state)) add("Створити повернення", "create_return");
		if (["refused", "returned"].includes(state)) add("Створити повернення від покупця", "customer_return");
		if (frm.doc.number) {
			frm.add_custom_button(__("Відкрити відстеження"), () => window.open(`https://novaposhta.ua/tracking/?cargo_number=${frm.doc.number}`), __("НП"));
		}
	},
});
