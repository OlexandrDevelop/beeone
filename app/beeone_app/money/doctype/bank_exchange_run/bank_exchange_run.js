// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Виконати обмін» of Клієнт-Банк (T-2549, docs/гроші/обмін-з-банком.md): the run is saved and `run` imports the
// statement or exports the payment orders; the result and the exchange log are shown.
frappe.ui.form.on("Bank Exchange Run", {
	refresh(frm) {
		const label = frm.doc.mode === "export_payments" ? __("Вивантажити платіжки") : __("Завантажити виписку");
		frm.add_custom_button(label, () => {
			const go = () =>
				frm.call({ method: "run", doc: frm.doc, freeze: true, freeze_message: __("Обмін з банком…") }).then((r) => {
					const res = r.message || {};
					const lines = [
						res.lines !== undefined ? `${__("Рядків виписки")}: ${res.lines}` : null,
						res.created_documents !== undefined ? `${__("Створено документів")}: ${res.created_documents}` : null,
						res.errors ? `${__("Помилок")}: ${res.errors}` : null,
					].filter(Boolean);
					frappe.msgprint({ title: label, indicator: res.errors ? "orange" : "green", message: lines.join("<br>") || __("Готово") });
					frm.reload_doc();
				});
			if (frm.is_dirty() || frm.is_new()) frm.save().then(go);
			else go();
		}).addClass("btn-primary");
		if (frm.doc.exchange_log) {
			frm.add_custom_button(__("Журнал обміну"), () => frappe.set_route("Form", "Exchange Log", frm.doc.exchange_log));
		}
	},
});
