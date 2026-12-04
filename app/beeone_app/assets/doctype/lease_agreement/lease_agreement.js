// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Lease Agreement form commands (MAI-018): «Отримати майно», «Повернути майно» (operating lease in the state
// «В оренді»), «Заповнити рівними платежами» (finance lease).
const LA_API = "beeone_app.assets.doctype.lease_agreement.";

frappe.ui.form.on("Lease Agreement", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.lease_kind === "finance") {
			frm.add_custom_button(__("Заповнити рівними платежами"), () => la_fill_equal(frm), __("Заповнити"));
		}
		frappe
			.call({ method: `${LA_API}lease_agreement.get_command_state`, args: { name: frm.doc.name } })
			.then((r) => {
				const s = r.message || {};
				frm.remove_custom_button(__("Отримати майно"));
				frm.remove_custom_button(__("Повернути майно"));
				if (s.can_receive) {
					frm.add_custom_button(__("Отримати майно"), () => la_open(frm, "make_receipt"));
				}
				if (s.can_return) {
					frm.add_custom_button(__("Повернути майно"), () => la_open(frm, "make_return"));
				}
			});
	},
});

// a dirty form is saved first; the new document is made on the server and opened unsaved
function la_open(frm, method) {
	const run = () =>
		frappe.call({
			method: `${LA_API}lease_agreement.${method}`,
			args: { name: frm.doc.name },
			callback(r) {
				if (r.message) {
					frappe.model.sync(r.message);
					frappe.set_route("Form", r.message.doctype, r.message.name);
				}
			},
		});
	if (frm.is_dirty()) {
		frm.save().then(run);
	} else {
		run();
	}
}

function la_fill_equal(frm) {
	const ask = () =>
		frappe.prompt(
			[
				{ fieldname: "months", label: __("Кількість місяців"), fieldtype: "Int", reqd: 1 },
				{ fieldname: "amount", label: __("Сума платежу"), fieldtype: "Currency", reqd: 1 },
				{
					fieldname: "first_date",
					label: __("Дата першого платежу"),
					fieldtype: "Date",
					reqd: 1,
					default: frm.doc.start_date,
				},
			],
			(v) =>
				frappe.call({
					method: `${LA_API}lease_agreement_form.fill_equal_payments`,
					args: { doc: frm.doc, months: v.months, amount: v.amount, first_date: v.first_date },
					callback(r) {
						if (!r.message) return;
						frm.clear_table("schedule");
						(r.message.schedule || []).forEach((row) => frm.add_child("schedule", row));
						["present_value", "recognised_value", "effective_rate"].forEach((f) =>
							frm.set_value(f, r.message[f])
						);
						frm.refresh_field("schedule");
					},
				}),
			__("Заповнити рівними платежами")
		);
	if ((frm.doc.schedule || []).length) {
		frappe.confirm(__("Графік платежів буде замінено. Продовжити?"), ask);
	} else {
		ask();
	}
}
