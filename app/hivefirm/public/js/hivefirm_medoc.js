// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Вивантажити в M.E.Doc» (docs/звітність/вивантаження-medoc.md): the command of the forms of the documents with an
// XML of ДПС (tax invoice, adjustment, regulated report) and the mass action of their lists; the mark
// «Вивантажено в M.E.Doc <дата>» of a form. The server builds and checks the files (tax_reporting/medoc_export.py).
frappe.provide("hivefirm.medoc");

hivefirm.medoc = {
	METHOD: "hivefirm.tax_reporting.medoc_export.",
	DOCTYPES: ["Tax Invoice", "Tax Invoice Adjustment", "Regulated Report"],

	save(file_name, content) {
		const bytes = Uint8Array.from(atob(content), (c) => c.charCodeAt(0));
		const type = file_name.endsWith(".zip") ? "application/zip" : "application/xml";
		const url = URL.createObjectURL(new Blob([bytes], { type }));
		const link = document.createElement("a");
		link.href = url;
		link.download = file_name;
		document.body.appendChild(link);
		link.click();
		link.remove();
		setTimeout(() => URL.revokeObjectURL(url), 1000);
	},

	export_document(frm) {
		return frappe
			.call({
				method: hivefirm.medoc.METHOD + "export_document",
				args: { doctype: frm.doctype, name: frm.docname },
				freeze: true,
				freeze_message: __("Формування і перевірка XML…"),
			})
			.then((r) => {
				if (!r.message) return;
				hivefirm.medoc.save(r.message.file_name, r.message.content);
				hivefirm.medoc.show_mark(frm);
			});
	},

	export_package(items, only_new) {
		return frappe
			.call({
				method: hivefirm.medoc.METHOD + "export",
				type: "POST",
				args: { items, only_new: only_new ? 1 : 0 },
				freeze: true,
				freeze_message: __("Формування і перевірка XML…"),
			})
			.then((r) => {
				const out = r.message || {};
				if (out.content) hivefirm.medoc.save(out.file_name, out.content);
				const lines = [__("Вивантажено документів: {0}, файлів: {1}", [out.documents || 0, out.files || 0])];
				if ((out.skipped || []).length) lines.push(__("Пропущено вже вивантажених: {0}", [out.skipped.length]));
				(out.errors || []).forEach((e) =>
					lines.push(`<a href="/app/${frappe.router.slug(e.doctype)}/${encodeURIComponent(e.name)}">${
						frappe.utils.escape_html(e.title)}</a>: <span class="text-danger">${frappe.utils.escape_html(e.error)}</span>`)
				);
				frappe.msgprint({
					title: __("Вивантаження в M.E.Doc"),
					indicator: (out.errors || []).length ? "orange" : "green",
					message: lines.join("<br>"),
				});
				return out;
			});
	},

	show_mark(frm) {
		frappe.xcall(hivefirm.medoc.METHOD + "last_export", { doctype: frm.doctype, name: frm.docname }).then((r) => {
			if (!r || frm.docname !== frm.doc.name) return;
			frm.dashboard.set_headline_alert(
				`${__("Вивантажено в M.E.Doc {0}", [frappe.datetime.str_to_user(r.exported_at)])} (${frappe.utils.escape_html(r.user_name || r.exported_by)})`,
				"blue"
			);
		});
	},
};

for (const doctype of hivefirm.medoc.DOCTYPES) {
	frappe.ui.form.on(doctype, {
		refresh(frm) {
			if (frm.is_new()) return;
			// the tax invoice and the adjustment have an XML only when posted (erpn_body)
			if (doctype !== "Regulated Report" && frm.doc.docstatus !== 1) return;
			frm.add_custom_button(__("Вивантажити в M.E.Doc"), () => hivefirm.medoc.export_document(frm), __("ДПС"));
			hivefirm.medoc.show_mark(frm);
		},
	});

	// the mass action of the list: the same zip for the checked documents
	const settings = (frappe.listview_settings[doctype] = frappe.listview_settings[doctype] || {});
	const onload = settings.onload;
	settings.onload = function (listview) {
		if (onload) onload.call(this, listview);
		listview.page.add_actions_menu_item(__("Вивантажити в M.E.Doc"), () => {
			const items = listview.get_checked_items(true).map((name) => ({ doctype, name }));
			if (!items.length) return frappe.msgprint(__("Виберіть документи"));
			hivefirm.medoc.export_package(items, 0);
		}, false);
	};
}
