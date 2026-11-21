// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

/**
 * Команда форми «Історія змін» (docs/адміністрування/журнал-змін.md): історія одного об'єкта
 * з журналу змін платформи (frappe.beeone.change_log.get_history) для DocType із
 * frappe.boot.hivefirm_change_log_doctypes.
 */

frappe.provide("hivefirm.change_history");

hivefirm.change_history.show = function (doctype, name) {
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
	if (!frm || frm.is_new() || !(frappe.boot.hivefirm_change_log_doctypes || []).includes(frm.doctype)) return;
	if (frm.page.menu && frm.page.menu.find("a.hf-change-history").length) return;
	const link = frm.page.add_menu_item(
		__("Change history"),
		function () {
			hivefirm.change_history.show(frm.doctype, frm.docname);
		},
		true
	);
	if (link) link.addClass("hf-change-history");
});
