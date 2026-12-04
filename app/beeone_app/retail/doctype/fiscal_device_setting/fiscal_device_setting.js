// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Fiscal Device Setting (ROZ-024): commands "Check Connection" and "X-Report"; the logic is server-side.
const FDS = "beeone_app.retail.doctype.fiscal_device_setting.fiscal_device_setting";

frappe.ui.form.on("Fiscal Device Setting", {
	refresh(frm) {
		if (frm.doc.provider === "vchasno_kasa" && !frm.doc.deletion_mark) {
			frm.add_custom_button(frm.is_new() ? __("Підключити за токеном") : __("Замінити токен"), () =>
				hf_connect_vchasno({ organization: frm.doc.organization, after: (res) => frappe.set_route("Form", "Fiscal Device Setting", res.name).then(() => cur_frm && cur_frm.reload_doc()) })
			);
		}
		if (frm.is_new() || frm.doc.deletion_mark) return;
		frm.add_custom_button(__("Check Connection"), () => {
			frappe.call({
				method: `${FDS}.check_connection`,
				args: { name: frm.doc.name },
				freeze: true,
				callback: (r) => {
					const res = r.message || {};
					frappe.show_alert({ message: res.ok ? __("Connection established") : res.message, indicator: res.ok ? "green" : "red" });
					frm.reload_doc();
				},
			});
		});
		frm.add_custom_button(__("X-Report"), () => {
			frappe.call({
				method: `${FDS}.x_report`,
				args: { name: frm.doc.name },
				freeze: true,
				callback: (r) => {
					const rows = Object.entries(r.message || {}).map(([k, v]) => `<tr><td>${frappe.utils.escape_html(k)}</td><td>${frappe.utils.escape_html(String(v))}</td></tr>`);
					frappe.msgprint({ title: __("X-Report"), message: `<table class="table table-bordered">${rows.join("")}</table>` });
				},
			});
		});
	},
});

frappe.ui.form.on("Fiscal Device Setting", { provider: (frm) => frm.refresh() });

// «Підключити Вчасно.Касу»: only the token is asked; the rest comes from the register (fiscal/vchasno_connect.py).
function hf_connect_vchasno(opts = {}) {
	const d = new frappe.ui.Dialog({
		title: __("Підключити Вчасно.Касу"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<ol class="text-muted small" style="padding-left:1.2em">
					<li>${__("Відкрийте")} <a href="https://kasa.vchasno.ua/" target="_blank" rel="noopener">kasa.vchasno.ua</a> → ${__("Дії з касою → Налаштування каси → блок «Токен»")}.</li>
					<li>${__("Натисніть «Згенерувати», скопіюйте токен і вставте нижче.")}</li>
					<li>${__("Ключ КЕП касира має бути у «Сховищі ключів» кабінету.")}</li></ol>`,
			},
			{ fieldname: "token", fieldtype: "Password", label: __("Токен каси"), reqd: 1 },
			{ fieldname: "organization", fieldtype: "Link", options: "Organization", label: __("Організація"),
				description: __("Необов'язково: визначиться сама за ЄДРПОУ каси"), default: opts.organization },
			{ fieldname: "pos_register", fieldtype: "Link", options: "POS Register", label: __("Каса РРО"),
				description: __("Необов'язково: якщо в організації одна каса без пристрою, вона підключиться сама") },
		],
		primary_action_label: __("Підключити"),
		primary_action(values) {
			frappe.call({
				method: "beeone_app.retail.fiscal.vchasno_connect.connect",
				args: values,
				freeze: true,
				freeze_message: __("Перевіряю касу у Вчасно.Касі…"),
				callback: (r) => {
					if (!r.message) return;
					d.hide();
					frappe.msgprint({ title: __("Вчасно.Каса підключена"), message: frappe.utils.escape_html(r.message.message), indicator: r.message.test ? "orange" : "green" });
					if (opts.after) opts.after(r.message);
					else frappe.set_route("Form", "Fiscal Device Setting", r.message.name);
				},
			});
		},
	});
	d.show();
}
