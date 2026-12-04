// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Команда форми «Історія змін» (docs/адміністрування/журнал-змін.md): історія одного об'єкта
 * з журналу змін платформи (frappe.beeone.change_log.get_history) для DocType із
 * frappe.boot.beeone_change_log_doctypes.
 */

frappe.provide("beeone_app.change_history");

beeone_app.change_history.show = function (doctype, name) {
	frappe.call({
		method: "frappe.beeone.change_log.get_history",
		args: { doctype: doctype, name: name },
		callback: function (r) {
			const esc = frappe.utils.escape_html;
			const entries = r.message || [];
			const rows = entries.length
				? entries
						.map(function (entry) {
							const changes = (entry.rows || [])
								.map(function (row) {
									return `<div>${esc(row.field)}: ${esc(row.old_value || "")} &rarr; ${esc(row.new_value || "")}</div>`;
								})
								.join("");
							return `<tr><td>${esc(frappe.datetime.str_to_user(entry.timestamp))}</td><td>${esc(entry.user || "")}</td><td>${esc(__(entry.action))}</td><td>${changes}</td></tr>`;
						})
						.join("")
				: `<tr><td colspan="4" class="text-muted">${__("No data")}</td></tr>`;
			const dialog = new frappe.ui.Dialog({ title: __("Change history"), size: "large" });
			dialog.$body.html(
				`<table class="table table-bordered hf-change-history"><thead><tr><th>${__("Date and Time")}</th><th>${__("User")}</th><th>${__("Action")}</th><th>${__("Changes")}</th></tr></thead><tbody>${rows}</tbody></table>`
			);
			dialog.show();
		},
	});
};

$(document).on("form-refresh", function (event, frm) {
	if (!frm || frm.is_new() || !(frappe.boot.beeone_change_log_doctypes || []).includes(frm.doctype)) return;
	if (frm.page.menu && frm.page.menu.find("a.hf-change-history").length) return;
	const link = frm.page.add_menu_item(
		__("Change history"),
		function () {
			beeone_app.change_history.show(frm.doctype, frm.docname);
		},
		true
	);
	if (link) link.addClass("hf-change-history");
});

// Команда форми «Позначити на видалення» (перемикач: повторний виклик знімає позначку)
// (docs/адміністрування/видалення-позначених.md): поле deletion_mark змінюється лише серверним методом.
$(document).on("form-refresh", function (event, frm) {
	if (!frm || frm.is_new() || !frm.meta.fields.some((df) => df.fieldname === "deletion_mark")) return;
	if (frm.page.menu && frm.page.menu.find("a.hf-deletion-mark").length) return;
	const marked = !!frm.doc.deletion_mark;
	const run = function (include_children) {
		frappe.call({
			method: "beeone_app.administration.deletion_mark.set_deletion_mark",
			args: { doctype: frm.doctype, name: frm.docname, mark: marked ? 0 : 1, include_children: include_children ? 1 : 0 },
			freeze: true,
			callback: function () {
				frm.reload_doc();
			},
		});
	};
	const link = frm.page.add_menu_item(
		marked ? __("Позначити на видалення") + " \u2713" : __("Позначити на видалення"), // the command toggles the mark; \u2713 — now marked
		function () {
			if (!marked && frm.doc.is_group) {
				frappe.confirm(
					__("Позначити також підлеглі елементи?"),
					function () { run(true); },
					function () { run(false); }
				);
			} else {
				run(false);
			}
		},
		true
	);
	if (link) link.addClass("hf-deletion-mark");
});
