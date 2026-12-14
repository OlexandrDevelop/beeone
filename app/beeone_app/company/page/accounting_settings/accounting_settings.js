// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Tabs by sections, search on top, buttons at the bottom.
// KOM-120: opening (current values), dot on changed sections, "Скасувати зміни".
// KOM-121: changing an element recalculates dependents and the cascade on the server, nothing is saved.
// KOM-124: search by option name, "Налаштувати" links next to the section flags.
// KOM-122: "Зберегти" calls save (confirmation, retry with confirmed), then reloads the state.
// KOM-123: errors of save: list over the buttons, highlighted elements with a hint; nothing is written.
// Access rules are added by KOM-126.
const AS_API = "beeone_app.company.page.accounting_settings.accounting_settings.";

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
	const errorBox = $('<div class="accounting-settings-errors alert alert-danger" style="display:none"></div>').appendTo(body);
	const footer = $('<div class="accounting-settings-buttons"></div>').appendTo(body);
	const ctrl = { search, tabs, footer, errorBox, layout: null, values: {}, controls: {} };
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

	function show_dirty(sections) {
		ctrl.layout.sections.forEach((section) => {
			tabs.find(`[data-section="${section.id}"] > h5`).toggleClass("changed", sections.includes(section.id));
		});
	}

	// a change of one element: the server returns the new values, availability and, for a main flag with
	// enabled dependents, the question; on "No" the previous values stay
	function on_change(fieldname, confirmed) {
		if (ctrl.busy) return;
		const value = ctrl.controls[fieldname].get_value();
		frappe
			.call(AS_API + "on_change", { values: ctrl.current, fieldname, value, confirmed: confirmed ? 1 : 0 })
			.then((r) => {
				const res = r.message;
				if (res.confirm) {
					frappe.confirm(
						__(res.confirm) + ". " + __("Продовжити?"),
						() => on_change(fieldname, true),
						() => apply(res)
					);
					return;
				}
				apply(res);
			});
	}

	// put values and states into the controls (on "No" they are the previous ones)
	function apply(res) {
		ctrl.busy = true;
		try {
			ctrl.current = res.values;
			Object.entries(ctrl.controls).forEach(([name, control]) => {
				const st = res.states[name] || {};
				control.df.read_only = st.read_only ? 1 : 0;
				control.df.hidden = st.hidden ? 1 : 0;
				control.df.description = st.hint || "";
				control.set_value(res.values[name]);
				control.refresh();
			});
		} finally {
			ctrl.busy = false;
		}
		show_dirty(res.dirty_sections || []);
	}

	// filter visible elements by the label, highlight matches, hide sections without matches
	function run_search() {
		frappe.call(AS_API + "search", { query: search.val() }).then((r) => {
			const res = r.message || { matches: [], sections: [] };
			const empty = !search.val().trim();
			tabs.find(".accounting-settings-element").each(function () {
				const hit = res.matches.includes($(this).attr("data-fieldname"));
				$(this).toggle(hit).toggleClass("search-match", hit && !empty);
			});
			ctrl.layout.sections.forEach((section) => {
				tabs.find(`[data-section="${section.id}"]`).toggle(res.sections.includes(section.id));
			});
		});
	}
	search.on("input", frappe.utils.debounce(run_search, 200));

	function render(state) {
		ctrl.values = state.values;
		ctrl.current = state.values;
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

	function clear_errors() {
		errorBox.hide().empty();
		tabs.find(".accounting-settings-element.has-error").removeClass("has-error").removeAttr("title");
	}

	// the summary as a list over the buttons; elements with errors are highlighted and get the text as a hint
	function show_errors(res) {
		clear_errors();
		const list = $("<ul>").appendTo(errorBox);
		res.errors.forEach((e) => {
			$("<li>").text(__(e.message)).appendTo(list);
			if (e.fieldname) {
				tabs.find(`[data-fieldname="${e.fieldname}"]`).addClass("has-error").attr("title", __(e.message));
			}
		});
		errorBox.show();
	}

	// "Зберегти": the server checks and writes in one transaction; a question is repeated with confirmed
	function save(confirmed) {
		clear_errors();
		frappe.call(AS_API + "save", { values: collect(), confirmed: confirmed ? 1 : 0 }).then((r) => {
			const res = r.message || {};
			if (res.confirm) {
				frappe.confirm(__(res.confirm), () => save(true));
				return;
			}
			if (res.errors && res.errors.length) {
				show_errors(res);
				return;
			}
			if (res.saved) {
				clear_errors();
				if (res.log_error) {
					frappe.show_alert({ message: __("Налаштування обліку: помилка журналу змін"), indicator: "orange" });
				}
				frappe.show_alert({ message: __("Збережено"), indicator: "green" });
				// the menu of the FOP mode changes with the option
				if ((res.changed || []).includes("use_fop_mode")) setTimeout(() => window.location.reload(), 800);
				frappe.call(AS_API + "get_state").then((s) => {
					render(s.message);
					show_dirty([]);
				});
			}
		});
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
				control.$input && control.$input.on("change", () => on_change(el.fieldname, false));
				ctrl.controls[el.fieldname] = control;
				if (el.configure) {
					const link = $('<a class="accounting-settings-configure"></a>')
						.text(__(el.configure.label))
						.attr("href", el.configure.route)
						.appendTo(holder);
					if (!el.configure.enabled) {
						link.addClass("disabled").attr("aria-disabled", "true").removeAttr("href");
					}
				}
			});
		});
		layout.buttons.forEach((label) => {
			const button = $('<button class="btn btn-default btn-sm">').text(__(label)).appendTo(footer);
			if (label === "Зберегти") {
				button.removeClass("btn-default").addClass("btn-primary").on("click", () => save(false));
			}
			if (label === "Закрити") {
				button.on("click", () => frappe.set_route("Workspaces"));
			}
			if (label === "Скасувати зміни") {
				button.on("click", () => frappe.call(AS_API + "cancel_changes").then((r) => render(r.message)));
			}
		});
	}

	// T-2731: майстер першого запуску і демодані — сторінка ядра «Початкове налаштування» (docs/адміністрування/перший-запуск.md)
	if (frappe.user.has_role("System Manager")) {
		page.add_inner_button(__("Початкове налаштування"), () => frappe.set_route("beeone-setup"));
	}

	frappe.call(AS_API + "get_layout").then((r) => {
		build(r.message);
		return frappe.call(AS_API + "get_state").then((s) => render(s.message));
	});
};
