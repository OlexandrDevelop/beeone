// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Вивантажити в M.E.Doc» (docs/звітність/вивантаження-medoc.md): the command of the forms of the documents with an
// XML of ДПС (tax invoice, adjustment, regulated report) and the mass action of their lists; the mark
// «Вивантажено в M.E.Doc <дата>» of a form. The server builds and checks the files (tax_reporting/medoc_export.py).
frappe.provide("beeone_app.medoc");

beeone_app.medoc = {
	METHOD: "beeone_app.tax_reporting.medoc_export.",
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
				method: beeone_app.medoc.METHOD + "export_document",
				args: { doctype: frm.doctype, name: frm.docname },
				freeze: true,
				freeze_message: __("Формування і перевірка XML…"),
			})
			.then((r) => {
				if (!r.message) return;
				beeone_app.medoc.save(r.message.file_name, r.message.content);
				beeone_app.medoc.show_mark(frm);
			});
	},

	export_package(items, only_new) {
		return frappe
			.call({
				method: beeone_app.medoc.METHOD + "export",
				type: "POST",
				args: { items, only_new: only_new ? 1 : 0 },
				freeze: true,
				freeze_message: __("Формування і перевірка XML…"),
			})
			.then((r) => {
				const out = r.message || {};
				if (out.content) beeone_app.medoc.save(out.file_name, out.content);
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
	DOCKING: "beeone_app.tax_reporting.medoc_docking.",
	CONNECTOR: "http://127.0.0.1:47321",

	connector(path, body, timeout_ms) {
		const controller = new AbortController();
		const timer = setTimeout(() => controller.abort(), timeout_ms || 15000);
		return fetch(beeone_app.medoc.CONNECTOR + path, {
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
			title: __("HiveFirm Конектор не відповідає"),
			fields: [{
				fieldtype: "HTML",
				options: `<div class="md-install">
					<p>${__("Щоб передавати документи в M.E.Doc в один клік, на цьому комп'ютері (де встановлено M.E.Doc) має працювати HiveFirm Конектор.")}</p>
					<ol class="md-steps">
						<li><b>${__("Завантажте")}</b> <a class="md-link" href="/assets/beeone_app/medoc/beeone-medoc.exe" download>beeone-medoc.exe</a>
							<span class="md-muted">(${__("32-розрядний M.E.Doc —")} <a class="md-link" href="/assets/beeone_app/medoc/beeone-medoc-32.exe" download>beeone-medoc-32.exe</a>)</span></li>
						<li><b>${__("Запустіть")}</b> ${__("один раз: програма встановиться сама і запускатиметься разом з Windows. На синьому вікні Windows — «Докладніше» → «Виконати однаково».")}</li>
						<li><b>${__("Дозвольте")}</b> ${__("цьому сайту передавати документи, коли конектор і браузер запитають.")}</li>
					</ol>
					<p class="md-muted">${__("Значок уже біля годинника? Відкрийте")} <a class="md-link" href="http://127.0.0.1:47321/v1/info" target="_blank">127.0.0.1:47321/v1/info</a>:
					${__("якщо там текст з «connector» — дозвольте сайту доступ до локальної мережі (значок ліворуч від адреси → «Доступ до локальної мережі» → «Дозволити») і оновіть сторінку.")}</p></div>`,
			}],
			primary_action_label: items && items.length ? __("Зберегти XML замість цього") : __("Зрозуміло"),
			primary_action() {
				d.hide();
				if (items && items.length) beeone_app.medoc.export_package(items, 0);
			},
		});
		d.show();
	},

	// the window of a transfer: a line per document of HiveFirm (wait → spinner → done / warning / error)
	progress(items, titles) {
		const esc = frappe.utils.escape_html;
		const d = new frappe.ui.Dialog({ title: __("Передача в M.E.Doc"), size: "large" });
		const $b = $(d.body).html(`<div class="md-progress">
			<div class="md-progress-head"><div class="md-progress-text">${__("Готуємо дані…")}</div><div class="md-progress-count"></div></div>
			<div class="md-bar"><i style="width: 0%"></i></div>
			<div class="md-progress-list">${items.map((it, i) => `<div class="md-pi" data-i="${i}"><span class="md-pi-ico wait"></span>
				<span class="md-pi-title">${esc(titles[i] || it.name)}</span><span class="md-pi-msg"></span></div>`).join("")}</div></div>`);
		d.$wrapper.find(".modal-footer").hide();
		d.show();
		const api = {
			text(t) { $b.find(".md-progress-text").text(t); },
			bar(done, all) {
				$b.find(".md-bar i").css("width", `${all ? Math.round((done * 100) / all) : 0}%`);
				$b.find(".md-progress-count").text(all ? `${done} / ${all}` : "");
			},
			set(i, state, msg) {
				const $r = $b.find(`.md-pi[data-i=${i}]`);
				$r.find(".md-pi-ico").attr("class", `md-pi-ico ${state}`);
				$r.find(".md-pi-msg").html(msg ? esc(msg) : "");
				if (state === "busy") $r[0].scrollIntoView({ block: "nearest" });
			},
			finish(summary, ok) {
				$b.find(".md-progress-text").html(`<span class="md-final ${ok ? "ok" : "warn"}">${esc(summary)}</span>`);
				d.set_primary_action(__("Готово"), () => d.hide());
				d.$wrapper.find(".modal-footer").show();
			},
			dialog: d,
		};
		return api;
	},

	// the blanks of the reports M.E.Doc has not taught yet: /v1/calibrate → save_calibration, one by one
	calibrate(forms, ui) {
		return forms.reduce((chain, form, i) => chain.then(() => {
			ui && ui.text(__("Налаштовую форму {0} у M.E.Doc ({1} з {2})…", [form.blank, i + 1, forms.length]));
			return beeone_app.medoc.connector("/v1/calibrate", form, 300000).then((answer) => {
				if (!answer.ok) throw new Error(__("Форма {0}: {1}", [form.blank, answer.message || answer.error]));
				return frappe.xcall("beeone_app.tax_reporting.medoc_forms.save_calibration", {
					blank: form.blank, result: answer, medoc_version: (beeone_app.medoc.info || {}).medoc || "" });
			});
		}), Promise.resolve());
	},

	// items [{doctype, name, title?}], opts {send: 0|1|2, open}; one push per document of HiveFirm (a report goes with
	// its appendices) so the window shows the progress; resolves to the states of the documents
	transfer(items, opts) {
		opts = opts || {};
		const titles = items.map((it) => it.title || `${__(it.doctype)} ${it.name}`);
		const clean = items.map((it) => ({ doctype: it.doctype, name: it.name, universal: it.universal ? 1 : 0 }));
		return beeone_app.medoc.connector("/v1/info").then((info) => {
			if (!info.ok) {
				if (info.error === "no_connector") beeone_app.medoc.no_connector(clean);
				else frappe.msgprint({ title: __("Медове стикування"), indicator: "red", message: frappe.utils.escape_html(info.message) });
				return null;
			}
			beeone_app.medoc.info = info;
			const ui = beeone_app.medoc.progress(clean, titles);
			const results = [];
			let done = 0, failed = 0, warned = 0;
			const payloads = () => frappe.xcall(beeone_app.medoc.DOCKING + "payloads", { items: clean });
			return payloads()
				.then((r) => (r.calibrate || []).length ? beeone_app.medoc.calibrate(r.calibrate, ui).then(payloads) : r)
				.then((r) => {
					const by_doc = {};
					for (const doc of r.docs || []) (by_doc[`${doc.doctype}\u0001${doc.name}`] = by_doc[`${doc.doctype}\u0001${doc.name}`] || []).push(doc);
					const errors = {};
					for (const e of r.errors || []) errors[`${e.doctype}\u0001${e.name}`] = e.error;
					ui.bar(0, clean.length);
					return clean.reduce((chain, it, i) => chain.then(() => {
						const key = `${it.doctype}\u0001${it.name}`;
						if (errors[key] || !by_doc[key]) {
							failed++;
							ui.set(i, "err", errors[key] || __("Форму звіту не налаштовано"));
							ui.bar(++done, clean.length);
							return;
						}
						ui.set(i, "busy", __("передаю…"));
						ui.text(__("Передаю {0} з {1}…", [i + 1, clean.length]));
						const docs = by_doc[key];
						return beeone_app.medoc.connector("/v1/push", {
							edrpou: docs[0].edrpou, dept: "", send: cint(opts.send), open: !!opts.open,
							docs: docs.map((d) => ({ id: d.id, blank: d.blank, period: d.period, steps: d.steps,
								kind: d.kind || "report", period_type: d.period_type || 0, parent: d.parent || undefined,
								number: d.number || undefined, date: d.date || undefined, attachments: d.attachments || undefined })),
						}, 600000).then((answer) => {
							const by_id = {};
							for (const res of answer.results || []) by_id[res.id] = res;
							const mine = docs.map((d) => ({ ...(by_id[d.id] || { ok: false, error: answer.error, message: answer.message }),
								id: d.id, parent: d.parent, doctype: it.doctype, name: it.name }));
							results.push(...mine);
							const bad = mine.find((x) => !x.ok);
							const warnings = mine.flatMap((x) => x.warnings || []);
							if (bad) { failed++; ui.set(i, "err", bad.message || bad.error); }
							else if (warnings.length) { warned++; ui.set(i, "warn", __("передано; зауваження: {0}", [warnings.slice(0, 3).join("; ")])); }
							else ui.set(i, "ok", docs.length > 1 ? __("передано разом з додатками ({0})", [docs.length - 1]) : __("передано"));
							ui.bar(++done, clean.length);
						});
					}), Promise.resolve());
				})
				.then(() => {
					const ok = results.filter((x) => x.ok);
					return (ok.length ? frappe.xcall(beeone_app.medoc.DOCKING + "save_results", { results }) : Promise.resolve({}))
						.then((states) => {
							const passed = clean.length - failed;
							ui.finish(failed
								? __("Передано {0} з {1}; з помилками: {2}", [passed, clean.length, failed])
								: __("Усі документи передано в M.E.Doc ({0})", [passed]) + (warned ? ` · ${__("із зауваженнями: {0}", [warned])}` : ""), !failed);
							return states;
						});
				})
				.catch((e) => {
					ui.finish(e.message || String(e), false);
					throw e;
				});
		});
	},

	show_mark(frm) {
		frappe.xcall(beeone_app.medoc.METHOD + "last_export", { doctype: frm.doctype, name: frm.docname }).then((r) => {
			if (!r || frm.docname !== frm.doc.name) return;
			frm.dashboard.set_headline_alert(
				`${__("Вивантажено в M.E.Doc {0}", [frappe.datetime.str_to_user(r.exported_at)])} (${frappe.utils.escape_html(r.user_name || r.exported_by)})`,
				"blue"
			);
		});
	},
};

for (const doctype of beeone_app.medoc.DOCTYPES) {
	frappe.ui.form.on(doctype, {
		refresh(frm) {
			if (frm.is_new()) return;
			// the tax invoice and the adjustment have an XML only when posted (erpn_body)
			if (doctype !== "Regulated Report" && frm.doc.docstatus !== 1) return;
			frm.add_custom_button(__("Передати в M.E.Doc"), () =>
				beeone_app.medoc.transfer([{ doctype, name: frm.docname, title: frm.doc.title || frm.docname }], { open: true }), __("ДПС"));
			frm.add_custom_button(__("Вивантажити в M.E.Doc"), () => beeone_app.medoc.export_document(frm), __("ДПС"));
			beeone_app.medoc.show_mark(frm);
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
			beeone_app.medoc.export_package(items, 0);
		}, false);
	};
}

// «Передати в M.E.Doc» of the primary documents (tax_reporting/medoc_primary.py): a posted shipment, act, invoice for
// payment, return; the reconciliation act is not posted in HiveFirm, so any saved one goes
beeone_app.medoc.PRIMARY = ["Sales Shipment", "Service Act", "Sales Invoice for Payment", "Reconciliation Act", "Customer Return", "Supplier Return"];
for (const doctype of beeone_app.medoc.PRIMARY) {
	frappe.ui.form.on(doctype, {
		refresh(frm) {
			if (frm.is_new() || frm.doc.deletion_mark) return;
			if (doctype !== "Reconciliation Act" && frm.doc.docstatus !== 1) return;
			frm.add_custom_button(__("Передати в M.E.Doc"), () =>
				beeone_app.medoc.transfer([{ doctype, name: frm.docname, title: `${__(doctype)} ${frm.doc.title || frm.docname}` }], { open: true }), __("ДПС"));
		},
	});
}

// «Передати в M.E.Doc як універсальний документ» (tax_reporting/medoc_universal.py): any saved document with an
// organization, the PDF of its print form attached — for the documents that have no blank of M.E.Doc of their own
$(document).on("form-refresh", (e, frm) => {
	if (!frm || frm.is_new() || !frm.meta || !frm.fields_dict.organization || !frm.doc.organization) return;
	if (frm.doc.docstatus === 2 || frm.doc.deletion_mark) return;
	frm.add_custom_button(__("Передати в M.E.Doc як універсальний документ"), () =>
		beeone_app.medoc.transfer([{ doctype: frm.doctype, name: frm.docname, universal: 1,
			title: `${__(frm.doctype)} ${frm.doc.title || frm.docname} (${__("універсальний документ")})` }], { open: true }), __("ДПС"));
});
