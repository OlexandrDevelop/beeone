// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Tabs by sections, search on top, buttons at the bottom.
// KOM-120: opening (current values), dot on changed sections, "Скасувати зміни".
// Editing, saving, search and access rules are added by KOM-121…KOM-126.
const AS_API = "hivefirm.company.page.accounting_settings.accounting_settings.";

frappe.pages["accounting-settings"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Налаштування обліку"),
		single_column: true,
	});
	const body = $(page.body);
	const search = $('<input type="text" class="form-control accounting-settings-search">')
		.attr("placeholder", __("Пошук за назвою опції"))
		.appendTo(body);
	const tabs = $('<div class="accounting-settings-tabs"></div>').appendTo(body);
	const footer = $('<div class="accounting-settings-buttons"></div>').appendTo(body);
	const ctrl = { search, tabs, footer, layout: null, values: {}, controls: {} };
	wrapper.accounting_settings = ctrl;

	const kinds = { check: "Check", link: "Link", date: "Date", int: "Int", float: "Float", currency: "Currency", select: "Data" };

	function collect() {
		const values = {};
		Object.entries(ctrl.controls).forEach(([name, control]) => (values[name] = control.get_value()));
		return values;
	}

	// a dot on the tab of every section whose values differ from the saved ones
	function mark_changed() {
		frappe.call(AS_API + "changed_sections", { values: collect() }).then((r) => {
			const changed = r.message || [];
			ctrl.layout.sections.forEach((section) => {
				tabs.find(`[data-section="${section.id}"] > h5`).toggleClass("changed", changed.includes(section.id));
			});
		});
	}

	function render(state) {
		ctrl.values = state.values;
		Object.entries(ctrl.controls).forEach(([name, control]) => {
			const st = state.states[name] || {};
			control.df.read_only = st.read_only ? 1 : 0;
			control.df.hidden = st.hidden ? 1 : 0;
			control.df.description = st.hint || "";
			control.set_value(state.values[name]);
			control.refresh();
		});
		mark_changed();
	}

	function build(layout) {
		ctrl.layout = layout;
		layout.sections.forEach((section) => {
			const tab = $('<div class="accounting-settings-section"></div>')
				.attr("data-section", section.id)
				.appendTo(tabs);
			$("<h5>").text(__(section.label)).appendTo(tab);
			section.elements.forEach((el) => {
				const holder = $("<div class='accounting-settings-element'>")
					.attr("data-fieldname", el.fieldname)
					.attr("data-kind", el.kind)
					.appendTo(tab);
				const df = { fieldname: el.fieldname, label: __(el.label), fieldtype: kinds[el.kind] || "Data" };
				if (el.kind === "link") df.options = el.options || "";
				const control = frappe.ui.form.make_control({ df, parent: holder, render_input: true });
				control.$input && control.$input.on("change", mark_changed);
				ctrl.controls[el.fieldname] = control;
			});
		});
		layout.buttons.forEach((label) => {
			const button = $('<button class="btn btn-default btn-sm">').text(__(label)).appendTo(footer);
			if (label === "Скасувати зміни") {
				button.on("click", () => frappe.call(AS_API + "cancel_changes").then((r) => render(r.message)));
			}
		});
	}

	frappe.call(AS_API + "get_layout").then((r) => {
		build(r.message);
		return frappe.call(AS_API + "get_state").then((s) => render(s.message));
	});
};
