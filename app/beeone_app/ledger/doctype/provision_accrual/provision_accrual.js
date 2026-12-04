// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// BUH-229: Provision Accrual form — the command «Заповнити» (calculation rows) and the state indicator.
// Source: docs/бухоблік/нарахування-резервів.md (Форми; Статуси).
frappe.ui.form.on("Provision Accrual", {
	refresh(frm) {
		const states = { 0: ["Чернетка", "gray"], 1: ["Проведено", "green"], 2: ["Скасовано", "red"] };
		const state = states[frm.doc.docstatus];
		if (state && !frm.is_new()) frm.page.set_indicator(__(state[0]), state[1]);
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Заповнити"), () => {
				frappe.call({
					method: "beeone_app.ledger.doctype.provision_accrual.provision_accrual_form.fill_rows",
					args: { doc: frm.doc },
					freeze: true,
					callback: (r) => {
						if (!r.message) return;
						frm.doc.rows = [];
						(r.message.rows || []).forEach((row) => frm.add_child("rows", row));
						["required_amount", "current_balance", "delta"].forEach((f) => frm.set_value(f, r.message[f]));
						frm.refresh_fields();
						frm.dirty();
					},
				});
			});
		}
	},
});
