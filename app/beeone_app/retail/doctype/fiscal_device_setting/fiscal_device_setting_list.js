// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Fiscal Device Setting list (ROZ-025): columns, filters, search, marked-for-deletion hidden by default.
frappe.listview_settings["Fiscal Device Setting"] = {
	add_fields: ["title", "provider", "fiscal_number", "organization", "connection_state", "deletion_mark"],
	hide_name_column: true,
	filters: [["deletion_mark", "=", 0]],

	// Picker: title, provider; search by title and fiscal number (search_fields of the DocType).
	get_form_link_filters() {
		return { deletion_mark: 0 };
	},

	onload(listview) {
		listview.page.add_inner_button(__("Підключити Вчасно.Касу"), () => hf_connect_vchasno({ after: () => listview.refresh() }));
	},
};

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

