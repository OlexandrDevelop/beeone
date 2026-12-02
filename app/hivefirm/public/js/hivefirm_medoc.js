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

	// «Медове стикування» (docs/звітність/медове-стикування.md): HiveFirm Конектор on this computer puts the documents
	// into M.E.Doc through COM, as «Медова стиковка» of 1С; the server only gives the payloads (tax_reporting/medoc_docking.py)
	DOCKING: "hivefirm.tax_reporting.medoc_docking.",
	CONNECTOR: "http://127.0.0.1:47321",

	connector(path, body, timeout_ms) {
		const controller = new AbortController();
		const timer = setTimeout(() => controller.abort(), timeout_ms || 15000);
		return fetch(hivefirm.medoc.CONNECTOR + path, {
			method: body === undefined ? "GET" : "POST",
			headers: body === undefined ? {} : { "Content-Type": "application/json" },
			body: body === undefined ? undefined : JSON.stringify(body),
			signal: controller.signal,
		})
			.then(
				(r) => r.json().catch(() => ({ ok: false, error: "bad_answer", message: __("Конектор відповів незрозуміло") })),
				() => ({ ok: false, error: "no_connector", message: __("HiveFirm Конектор не запущено на цьому комп'ютері") })
			)
			.finally(() => clearTimeout(timer));
	},

	no_connector(items) {
		const d = new frappe.ui.Dialog({
			title: __("HiveFirm Конектор не знайдено"),
			fields: [{
				fieldtype: "HTML",
				options: `<p>${__("Щоб передавати документи в M.E.Doc в один клік, на цьому комп'ютері (де встановлено M.E.Doc) має працювати HiveFirm Конектор.")}</p>
					<ol><li>${__("Завантажте конектор:")} <a href="/assets/hivefirm/medoc/hivefirm-medoc.exe" download style="color: var(--blue-500); text-decoration: underline;">hivefirm-medoc.exe</a>
					(${__("для 32-розрядного M.E.Doc —")} <a href="/assets/hivefirm/medoc/hivefirm-medoc-32.exe" download style="color: var(--blue-500); text-decoration: underline;">hivefirm-medoc-32.exe</a>).</li>
					<li>${__("Запустіть його один раз: він встановиться сам і запускатиметься разом з Windows.")}</li>
					<li>${__("Дозвольте цьому сайту передавати документи, коли конектор запитає.")}</li></ol>
					<p class="small">${__("Конектор уже запущено (є значок біля годинника)? Відкрийте")} <a href="http://127.0.0.1:47321/v1/info" target="_blank" style="color: var(--blue-500); text-decoration: underline;">http://127.0.0.1:47321/v1/info</a>:
					${__("якщо там текст з «connector», дозвольте цьому сайту доступ до пристроїв локальної мережі (значок ліворуч від адреси сайту → «Доступ до локальної мережі» → «Дозволити») і оновіть сторінку.")}</p>
					<p class="text-muted small">${__("Без конектора документи можна зберегти файлом XML і імпортувати в M.E.Doc вручну.")}</p>`,
			}],
			primary_action_label: __("Зберегти XML"),
			primary_action() {
				d.hide();
				hivefirm.medoc.export_package(items, 0);
			},
		});
		d.show();
	},

	// items [{doctype, name}], opts {send: 0|1|2, open}; resolves to the states of the documents
	transfer(items, opts) {
		opts = opts || {};
		let errors = [];
		return hivefirm.medoc.connector("/v1/info").then((info) => {
			if (!info.ok) {
				if (info.error === "no_connector") hivefirm.medoc.no_connector(items);
				else frappe.msgprint({ title: __("Медове стикування"), indicator: "red", message: frappe.utils.escape_html(info.message) });
				return null;
			}
			frappe.dom.freeze(__("Передаємо до M.E.Doc…"));
			return frappe
				.xcall(hivefirm.medoc.DOCKING + "payloads", { items })
				.then((r) => {
					errors = (r.errors || []).slice();
					const by_firm = {};
					for (const doc of r.docs || []) (by_firm[doc.edrpou] = by_firm[doc.edrpou] || []).push(doc);
					return Object.keys(by_firm).reduce((chain, edrpou) => chain.then((all) =>
						hivefirm.medoc.connector("/v1/push", {
							edrpou, dept: "", send: cint(opts.send), open: !!opts.open,
							docs: by_firm[edrpou].map((d) => ({ id: d.id, blank: d.blank, period: d.period, steps: d.steps })),
						}, 600000).then((answer) => {
							const by_id = {};
							for (const res of answer.results || []) by_id[res.id] = res;
							for (const d of by_firm[edrpou]) {
								const res = by_id[d.id] || { ok: false, error: answer.error, message: answer.message };
								all.push({ ...res, doctype: d.doctype, name: d.name });
								if (!res.ok) errors.push({ doctype: d.doctype, name: d.name, error: res.message || res.error });
							}
							return all;
						})), Promise.resolve([]));
				})
				.then((results) => {
					const done = results.filter((x) => x.ok);
					return (done.length ? frappe.xcall(hivefirm.medoc.DOCKING + "save_results", { results: done }) : Promise.resolve({}))
						.then((states) => {
							frappe.dom.unfreeze();
							hivefirm.medoc.report(done, errors);
							return states;
						});
				})
				.catch((e) => {
					frappe.dom.unfreeze();
					throw e;
				});
		});
	},

	report(done, errors) {
		const esc = frappe.utils.escape_html;
		const lines = [__("Передано в M.E.Doc: {0}", [done.length])];
		for (const x of done) {
			if ((x.warnings || []).length) lines.push(`<span class="text-muted small">${esc(x.name)}: ${esc(x.warnings.join("; "))}</span>`);
		}
		for (const e of errors) {
			lines.push(`<a href="/app/${frappe.router.slug(e.doctype)}/${encodeURIComponent(e.name)}">${esc(e.name)}</a>: <span class="text-danger">${esc(e.error || "")}</span>`);
		}
		frappe.msgprint({ title: __("Медове стикування"), indicator: errors.length ? "orange" : "green", message: lines.join("<br>") });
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
			if (doctype !== "Regulated Report") {
				frm.add_custom_button(__("Передати в M.E.Doc"), () =>
					hivefirm.medoc.transfer([{ doctype, name: frm.docname }], { open: true }), __("ДПС"));
			}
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
