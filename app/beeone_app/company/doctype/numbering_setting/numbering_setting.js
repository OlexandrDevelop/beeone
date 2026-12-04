// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// KOM-169. Source of truth: docs/компанія/нумерація.md, «Форми».
// The form has one column; on the right «Приклад номера» is the server example of the current values.
var NUMBERING = "beeone_app.company.numbering";
const EXAMPLE_FIELDS = ["date_field", "prefix", "separator", "digits", "scope_chars", "reset"];

function show_example(frm) {
	const sidebar = frm.page.sidebar;
	if (!sidebar) return;
	let box = sidebar.find(".numbering-example");
	if (!box.length) {
		box = $('<div class="numbering-example sidebar-section"></div>').prependTo(sidebar);
	}
	frappe.call({
		method: `${NUMBERING}.example_for`,
		args: { values: frm.doc },
		callback: (r) => {
			box.html(
				`<div class="text-muted small">${__("Number Example")}</div>` +
					`<div><b>${frappe.utils.escape_html(r.message || "")}</b></div>`
			);
		},
	});
}

frappe.ui.form.on("Numbering Setting", {
	refresh(frm) {
		show_example(frm);
	},
});

for (const fieldname of EXAMPLE_FIELDS) {
	frappe.ui.form.on("Numbering Setting", { [fieldname]: (frm) => show_example(frm) });
}
