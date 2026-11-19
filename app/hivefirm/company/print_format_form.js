// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Print Format editor (KOM-176): tabs «Шаблон», «Стилі», «Параметри сторінки», «Перегляд».
// The sections of the form are grouped under a tab strip; the preview calls hivefirm.company.api.preview.
const COMPANY_API = "hivefirm.company.api";
const TABS = [
	{ key: "template", label: "Template", sections: ["section_break_6"] },
	{ key: "styles", label: "Styles", sections: ["css_section"] },
	{ key: "page", label: "Page Settings", sections: ["section_break_9"] },
	{ key: "preview", label: "Preview", sections: [] },
];

frappe.ui.form.on("Print Format", {
	refresh(frm) {
		frm.set_df_property("print_format_type", "read_only", frm.doc.standard === "Yes" ? 1 : 0);
		render_tabs(frm);
		show_tab(frm, frm._hf_tab || "template");
	},

	doc_type(frm) {
		frm._hf_preview_doc = null;
		render_preview(frm);
	},
});

function render_tabs(frm) {
	if (frm._hf_tabs) frm._hf_tabs.remove();
	const strip = $(`<ul class="nav nav-tabs hivefirm-print-tabs" style="margin-bottom: 10px;"></ul>`);
	TABS.forEach((tab) => {
		$(`<li class="nav-item"><a class="nav-link" data-tab="${tab.key}" href="#">${__(tab.label)}</a></li>`)
			.appendTo(strip)
			.on("click", (e) => {
				e.preventDefault();
				show_tab(frm, tab.key);
			});
	});
	frm.layout.wrapper.before(strip);
	frm._hf_tabs = strip;
	if (!frm._hf_preview) {
		frm._hf_preview = $(`<div class="hivefirm-print-preview" style="display:none;"></div>`);
		frm.layout.wrapper.after(frm._hf_preview);
	}
}

function show_tab(frm, key) {
	frm._hf_tab = key;
	frm._hf_tabs.find("a").removeClass("active").filter(`[data-tab="${key}"]`).addClass("active");
	const shown = new Set(TABS.find((t) => t.key === key).sections);
	TABS.forEach((tab) =>
		tab.sections.forEach((section) => {
			const field = frm.fields_dict[section];
			if (field && field.wrapper) $(field.wrapper).closest(".form-section").toggle(shown.has(section));
		})
	);
	// the header section (document type, name, language, flags) stays on every tab
	frm._hf_preview.toggle(key === "preview");
	if (key === "preview") render_preview(frm);
}

function render_preview(frm) {
	if (frm._hf_tab !== "preview") return;
	const box = frm._hf_preview.empty();
	if (frm.is_new() || !frm.doc.doc_type) {
		box.append(`<p class="text-muted">${__("Save the form to see the preview")}</p>`);
		return;
	}
	const picker = frappe.ui.form.make_control({
		parent: $("<div></div>").appendTo(box),
		df: {
			fieldtype: "Link",
			fieldname: "preview_doc",
			label: __("Document"),
			options: frm.doc.doc_type,
			change() {
				frm._hf_preview_doc = picker.get_value();
				load_preview(frm, result);
			},
		},
		render_input: true,
	});
	if (frm._hf_preview_doc) picker.set_value(frm._hf_preview_doc);
	const result = $(`<div class="hivefirm-print-result" style="margin-top: 10px;"></div>`).appendTo(box);
	if (frm._hf_preview_doc) load_preview(frm, result);
}

function load_preview(frm, result) {
	result.empty();
	if (!frm._hf_preview_doc) return;
	frappe.call({
		method: `${COMPANY_API}.preview`,
		args: { print_format: frm.doc.name, docname: frm._hf_preview_doc },
		callback(r) {
			const value = r.message;
			if (value && value.error) {
				result.append($(`<div class="alert alert-danger"></div>`).text(value.error));
			} else {
				result.append($(`<div class="print-preview-frame" style="border: 1px solid var(--border-color); padding: 10px;"></div>`).html(value || ""));
			}
		},
	});
}
