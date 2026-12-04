// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Electronic filing to ДПС (docs/звітність/подання-звітності.md): «Підписати й надіслати» of the tax invoices, the
// adjustments and the reports, «Оновити квитанції» of the journal «Підписані документи», «Перевірити ключ» of the
// submission setting. The key stays on the server: the browser only asks the server to sign and send.
frappe.provide("beeone_app.e_filing");

beeone_app.e_filing = {
	send(frm) {
		frappe.confirm(__("Підписати КЕП організації і надіслати документ у ДПС?"), () =>
			frappe
				.call({
					method: "beeone_app.tax_reporting.e_filing.sign_and_send",
					args: { doctype: frm.doctype, name: frm.docname },
					freeze: true,
					freeze_message: __("Підпис і надсилання в ДПС…"),
				})
				.then((r) => {
					const status = r.message && r.message.status;
					frappe.show_alert({
						message: status === "rejected" ? __("ДПС не прийняла документ") : __("Документ надіслано в ДПС"),
						indicator: status === "rejected" ? "red" : "green",
					});
					frm.reload_doc();
				})
		);
	},
	refresh(frm) {
		frappe
			.call({
				method: "beeone_app.tax_reporting.e_filing.refresh_receipts",
				args: { name: frm.docname },
				freeze: true,
				freeze_message: __("Запит квитанцій ДПС…"),
			})
			.then(() => frm.reload_doc());
	},
	verify_key(frm) {
		const run = () =>
			frappe
				.call({
					method: "beeone_app.tax_reporting.e_filing.verify_key",
					args: { setting: frm.docname },
					freeze: true,
					freeze_message: __("Перевірка ключа…"),
				})
				.then((r) => {
					const info = r.message || {};
					frappe.msgprint({
						title: __("Ключ прочитано"),
						indicator: "green",
						message: `${frappe.utils.escape_html(info.certificate_holder || "")}<br>${__("Код")}: ${
							info.certificate_code || "—"
						}<br>${__("Чинний")}: ${info.certificate_valid_from || "?"} — ${info.certificate_valid_to || "?"}<br>${
							frappe.utils.escape_html(info.certificate_issuer || "")
						}`,
					});
					frm.reload_doc();
				});
		if (frm.is_dirty()) frm.save().then(run);
		else run();
	},
};

const SENDABLE = ["Tax Invoice", "Tax Invoice Adjustment"];
for (const doctype of SENDABLE) {
	frappe.ui.form.on(doctype, {
		refresh(frm) {
			const status = frm.doc.erpn_status || "not_registered";
			if (frm.doc.docstatus === 1 && ["not_registered", "signed", "rejected"].includes(status)) {
				frm.add_custom_button(__("Підписати й надіслати в ЄРПН"), () => beeone_app.e_filing.send(frm), __("ДПС"));
			}
		},
	});
}

frappe.ui.form.on("Signed Document", {
	refresh(frm) {
		if (["signed", "sent"].includes(frm.doc.status) && frm.doc.dps_id) {
			frm.add_custom_button(__("Оновити квитанції"), () => beeone_app.e_filing.refresh(frm));
		}
	},
});

frappe.ui.form.on("Reporting Setting", {
	refresh(frm) {
		if (!frm.is_new() && frm.doc.provider === "dstu_server") {
			frm.add_custom_button(__("Перевірити ключ"), () => beeone_app.e_filing.verify_key(frm));
		}
	},
});

frappe.ui.form.on("Regulated Report", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(
			__("Сформувати XML"),
			() => window.open(`/api/method/beeone_app.tax_reporting.xml_export.download_xml?name=${encodeURIComponent(frm.docname)}`),
			__("ДПС")
		);
		if (frm.doc.docstatus === 1 && !["sent", "accepted"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Підписати й надіслати в ДПС"), () => beeone_app.e_filing.send(frm), __("ДПС"));
		}
	},
});
