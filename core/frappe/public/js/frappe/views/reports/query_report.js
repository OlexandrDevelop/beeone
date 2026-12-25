// Copyright (c) 2018, Frappe Technologies Pvt. Ltd. and Contributors
// MIT License. See license.txt
import DataTable, { BIG_REPORT_ROWS } from "../../ui/datatable";

// Expose DataTable globally to allow customizations.
window.DataTable = DataTable;

frappe.provide("frappe.widget.utils");
frappe.provide("frappe.views");
frappe.provide("frappe.query_reports");

frappe.standard_pages["query-report"] = function (page_name) {
	var wrapper = frappe.container.add_page(page_name || "query-report");

	frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Query Report"),
		single_column: true,
	});

	const report = new frappe.views.QueryReport({
		parent: wrapper,
	});
	frappe.query_report = report;

	$(wrapper).bind("show", function () {
		// beeone: every window has its own report; the shown one is the current report
		frappe.query_report = report;
		// beeone: activating an already loaded report window through the shell does not reload it
		if (beeone?.shell?.windows?.wins?.syncing && report.init_promise) return;
		report.show();
	});
};

frappe.views.QueryReport = class QueryReport extends frappe.views.BaseList {
	show() {
		this.init().then(() => this.load());
	}

	init() {
		if (this.init_promise) {
			return this.init_promise;
		}

		let tasks = [
			this.setup_defaults,
			this.setup_page,
			this.setup_report_wrapper,
			this.setup_events,
		].map((fn) => fn.bind(this));
		this.init_promise = frappe.run_serially(tasks);
		this.boolean_labels = { 1: __("Yes"), 0: __("No") };
		return this.init_promise;
	}

	setup_defaults() {
		this.route = frappe.get_route();
		this.page_name = frappe.get_route_str();

		// Setup buttons
		this.primary_action = null;

		// throttle refresh for 300ms
		this.refresh = frappe.utils.throttle(this.refresh, 300);

		this.ignore_prepared_report = false;
		this.menu_items = [];
	}

	update_url_with_filters() {
		if (frappe.get_route_str() == this.page_name) {
			window.history.replaceState(null, null, this.get_url_with_filters());
		}
	}

	get_url_with_filters() {
		let query_params = new URLSearchParams();
		if (this.prepared_report_name) {
			query_params.append("prepared_report_name", this.prepared_report_name);
		} else {
			Object.entries(this.get_filter_values()).map(([field, value], _idx) => {
				// multiselects
				if (Array.isArray(value)) {
					if (!value.length) return "";
					value = JSON.stringify(value);
				}
				query_params.append(field, value);
			});
		}
		let full_url = window.location.href.replace(window.location.search, "");
		if (query_params.toString()) {
			full_url += "?" + query_params.toString();
		}
		return full_url;
	}

	set_default_secondary_action() {
		this.refresh_button && this.refresh_button.remove();
		this.refresh_button = this.page.add_action_icon(
			"refresh-cw",
			() => {
				this.setup_progress_bar();
				this.refresh();
			},
			"",
			__("Reload Report")
		);
	}

	// beeone: one menu, «Дії» (user 2026-11-23). Settings (the tabs «Структура» and «Колонки») come first, then the
	// items of the former menu "..."; that menu keeps only the copies for a narrow screen and is hidden on a wide one.
	set_menu_items() {
		this.set_default_secondary_action();
		this.set_actions();
	}

	set_actions() {
		const actions = __("Actions");
		if (frappe.beeone_report_structure) {
			this.page.add_inner_button(
				__("Settings..."),
				() => frappe.beeone_report_structure.open(this),
				actions
			);
		}
		// not in a report (user 2026-11-23): the report form, auto email and user permissions are set elsewhere
		const hidden = [__("Edit"), __("Setup Auto Email"), __("User Permissions")];
		(this.menu_items || []).forEach((item) => {
			if (item.class === "visible-xs" || (item.condition && item.condition() === false)) return;
			if (hidden.includes(item.label)) return;
			this.page.add_inner_button(item.label, item.action, actions);
		});
	}

	get_no_result_message() {
		return frappe.ui.empty_state({ icon: "sheet", title: __("Nothing to show") })[0].outerHTML;
	}

	setup_events() {
		frappe.realtime.on("report_generated", (data) => {
			this.toggle_primary_button_disabled(false);
			if (data.report_name) {
				// If generated report and currently active Prepared Report has same fiters
				// then refresh the Prepared Report
				// Otherwise show alert with the link to the Prepared Report
				if (data.name == this.prepared_report_doc_name) {
					this.refresh();
				} else {
					let alert_message = `Report ${this.report_name} generated.
						<a href="#query-report/${this.report_name}/?prepared_report_name=${data.name}">View</a>`;
					frappe.show_alert({ message: alert_message, indicator: "orange" });
				}
			}
		});
		this.page.wrapper.on("click", "[data-action]", (e) => {
			let action_name = $(e.currentTarget).data("action");
			let action = this[action_name];
			if (action.call) {
				action.call(this, e);
			}
		});
	}

	load() {
		if (frappe.get_route().length < 2) {
			this.toggle_nothing_to_show(true);
			return;
		}

		let route_options = {};
		route_options = Object.assign(route_options, frappe.route_options);

		if (this.report_name !== frappe.get_route()[1]) {
			// different report
			this.load_report(route_options);
		} else if (frappe.has_route_options()) {
			// filters passed through routes
			// so refresh report again
			this.refresh_report(route_options);
		} else {
			// same report — preserve filters/column widths but refresh
			// report_doc so menu items (e.g. Documentation link) stay in sync
			this.get_report_doc().then(() => {
				this.page.clear_menu();
				this.menu_items = this.get_menu_items();
				this.set_menu_items();
			});
		}
	}

	load_report(route_options) {
		this.page.clear_inner_toolbar();
		this.page.clear_menu();
		this.route = frappe.get_route();
		this.page_name = frappe.get_route_str();
		this.report_name = this.route[1];
		this.page_title = __(this.report_name);
		this.show_save = false;
		this.menu_items = this.get_menu_items();
		this.datatable = null;
		this.export_dialog = null;

		frappe.run_serially([
			() => this.get_report_doc(),
			() => this.get_report_settings(),
			() => this.add_translate_data_checkbox(),
			() => this.setup_progress_bar(),
			() => this.setup_page_head(),
			() => this.refresh_report(route_options),
			() => this.add_chart_buttons_to_toolbar(true),
			() => this.add_card_button_to_toolbar(true),
		]);
	}

	set_related_reports_dropdown() {
		// singleton frappe.query_report reuses this.page across navigation, so
		// tear down the previous dropdown (closes any open panel, unbinds the
		// trigger) before rebuilding for the current report.
		this.related_reports_dropdown?.data("es-dropdown")?.destroy();
		this.related_reports_dropdown?.remove();
		this.related_reports_dropdown = null;

		if (!this.report_name || !this.report_doc) return;
		const report_name = this.report_name;

		// If we're viewing a Custom Report, its "family" is anchored on the
		// report it was saved from; otherwise the current report is the base.
		const is_custom = this.report_doc.report_type === "Custom Report";
		const base_report_name = (is_custom && this.report_doc.reference_report) || report_name;

		// Siblings: every Custom Report saved from the same base. get_list
		// respects the user's read permission, so reports they can't view are
		// filtered out automatically.
		const get_siblings = frappe.db.get_list("Report", {
			filters: {
				reference_report: base_report_name,
				report_type: "Custom Report",
				disabled: 0,
			},
			fields: ["name", "report_name"],
			order_by: "report_name asc",
			limit: 0,
		});

		// The base/parent report itself, only needed when we're viewing one of
		// its variants (so it can be listed alongside the siblings).
		const get_base =
			base_report_name !== report_name
				? frappe.db.get_value("Report", base_report_name, "report_name")
				: Promise.resolve(null);

		return Promise.all([get_siblings, get_base]).then(([siblings, base]) => {
			if (this.report_name !== report_name) return;

			const related = (siblings || []).filter((r) => r.name !== report_name);

			if (base_report_name !== report_name) {
				related.unshift({
					name: base_report_name,
					report_name: base?.message?.report_name || base_report_name,
				});
			}

			if (!related.length) return;

			const options = related.map((r) => ({
				label: r.report_name || r.name,
				onclick: () => frappe.set_route("query-report", r.name),
			}));

			// position the trigger before the "Actions" group; it's a
			// frappe.ui.button, so it matches the neighbouring toolbar buttons
			this.related_reports_dropdown = frappe.ui.dropdown({
				button: {
					label: __("Related Reports"),
					icon_right: "chevrons-up-down",
					css_class: "ellipsis",
				},
				options,
			});
			this.related_reports_dropdown.prependTo(this.page.custom_actions);
		});
	}

	// beeone: no "Create Card" in a report (user 2026-11-23)
	add_card_button_to_toolbar() {}

	add_chart_buttons_to_toolbar(show) {
		if (!frappe.model.can_create("Dashboard Chart")) return;
		if (show) {
			this.create_chart_button && this.create_chart_button.remove();
			this.create_chart_button = this.page.add_inner_button(
				__("Set Chart"),
				() => {
					this.open_create_chart_dialog();
				},
				__("Actions")
			);

			if (this.chart_fields || this.chart_options) {
				this.add_to_dashboard_button && this.add_to_dashboard_button.remove();
				this.add_to_dashboard_button = this.page.add_inner_button(
					__("Add Chart to Dashboard"),
					() => {
						this.add_chart_to_dashboard();
					},
					__("Actions")
				);
			}
		} else {
			this.create_chart_button && this.create_chart_button.remove();
			this.add_to_dashboard_button && this.add_to_dashboard_button.remove();
		}
	}

	add_card_to_dashboard() {
		let field_options = frappe.report_utils.get_field_options_from_report(
			this.columns,
			this.raw_data
		);
		const dashboard_field = frappe.dashboard_utils.get_dashboard_link_field();
		const set_standard = frappe.boot.developer_mode;

		const dialog = new frappe.ui.Dialog({
			title: __("Create Card"),
			fields: [
				{
					fieldname: "report_field",
					label: __("Field"),
					fieldtype: "Select",
					options: field_options.numeric_fields,
				},
				{
					fieldname: "cb_1",
					fieldtype: "Column Break",
				},
				{
					fieldname: "report_function",
					label: __("Function"),
					options: ["Sum", "Average", "Minimum", "Maximum"],
					fieldtype: "Select",
				},
				{
					fieldname: "sb_1",
					label: __("Add to Dashboard"),
					fieldtype: "Section Break",
				},
				dashboard_field,
				{
					fieldname: "cb_2",
					fieldtype: "Column Break",
				},
				{
					fieldname: "label",
					label: __("Card Label"),
					fieldtype: "Data",
				},
			],
			primary_action_label: __("Add"),
			primary_action: (values) => {
				if (!values.label) {
					values.label = `${values.report_function} of ${toTitle(values.report_field)}`;
				}
				this.create_number_card(values, values.dashboard, values.label, set_standard);
				dialog.hide();
			},
		});

		dialog.show();
	}

	add_chart_to_dashboard() {
		if (this.chart_fields || this.chart_options) {
			const dashboard_field = frappe.dashboard_utils.get_dashboard_link_field();
			const set_standard = frappe.boot.developer_mode;

			const dialog = new frappe.ui.Dialog({
				title: __("Create Chart"),
				fields: [
					{
						fieldname: "dashboard_chart_name",
						label: __("Chart Name"),
						fieldtype: "Data",
					},
					dashboard_field,
				],
				primary_action_label: __("Add"),
				primary_action: (values) => {
					this.create_dashboard_chart(
						this.chart_fields || this.chart_options,
						values.dashboard,
						values.dashboard_chart_name,
						set_standard
					);
					dialog.hide();
				},
			});

			dialog.show();
		} else {
			frappe.msgprint(__("Please Set Chart"));
		}
	}

	create_number_card(values, dashboard_name, card_name, set_standard) {
		let args = {
			dashboard: dashboard_name || null,
			type: "Report",
			report_name: this.report_name,
			filters_json: JSON.stringify(this.get_filter_values()),
			set_standard: set_standard,
		};
		Object.assign(args, values);

		this.add_to_dashboard(
			"frappe.desk.doctype.number_card.number_card.create_report_number_card",
			args,
			dashboard_name,
			card_name,
			"Number Card"
		);
	}

	create_dashboard_chart(chart_args, dashboard_name, chart_name, set_standard) {
		let args = {
			dashboard: dashboard_name || null,
			chart_type: "Report",
			report_name: this.report_name,
			type: chart_args.chart_type || frappe.model.unscrub(chart_args.type),
			color: chart_args.color,
			filters_json: JSON.stringify(this.get_filter_values()),
			custom_options: {},
			set_standard: set_standard,
		};

		for (let key in chart_args) {
			if (key != "data") {
				args["custom_options"][key] = chart_args[key];
			}
		}

		if (this.chart_fields) {
			let x_field_title = toTitle(chart_args.x_field);
			let y_field_title = toTitle(chart_args.y_fields[0]);
			chart_name = chart_name || `${this.report_name}: ${x_field_title} vs ${y_field_title}`;

			Object.assign(args, {
				chart_name: chart_name,
				x_field: chart_args.x_field,
				y_axis: chart_args.y_axis_fields.map((f) => {
					return { y_field: f.y_field, color: f.color };
				}),
				use_report_chart: 0,
			});
		} else {
			chart_name = chart_name || this.report_name;
			Object.assign(args, {
				chart_name: chart_name,
				use_report_chart: 1,
			});
		}

		this.add_to_dashboard(
			"frappe.desk.doctype.dashboard_chart.dashboard_chart.create_report_chart",
			args,
			dashboard_name,
			chart_name,
			"Dashboard Chart"
		);
	}

	add_to_dashboard(method, args, dashboard_name, name, doctype) {
		frappe.xcall(method, { args: args }).then(() => {
			let message;
			if (dashboard_name) {
				let dashboard_route_html = `<a href="/desk/dashboard-view/${dashboard_name}">${dashboard_name}</a>`;
				message = __("New {0} {1} added to Dashboard {2}", [
					__(doctype),
					name,
					dashboard_route_html,
				]);
			} else {
				message = __("New {0} {1} created", [__(doctype), name]);
			}

			frappe.msgprint(message, __("New {0} Created", [__(doctype)]));
		});
	}

	refresh_report(route_options) {
		this.prepared_report_name = null; // this should be set only if prepared report is EXPLICITLY requested
		this.toggle_message(true);
		this.toggle_report(false);

		return frappe.run_serially([
			() => this.setup_filters(),
			() => (this._no_refresh = true),
			() => this.set_route_filters(route_options),
			() => this.page.clear_custom_actions(),
			// beeone: the items of «Дії» first, the buttons of the report (onload) after them
			() => this.set_actions(),
			() => this.report_settings.onload && this.report_settings.onload(this),
			() => {
				this._no_refresh = false;
				// beeone: a set_filter_value started in onload (not awaited) must not put the suppression back
				this._no_refresh_epoch = (this._no_refresh_epoch || 0) + 1;
			},
			() => this.refresh(),
			// rebuild the dropdown here (not in load_report) because
			// clear_custom_actions() above wipes it, and refresh_report also runs
			// on its own when returning to a report with filters in the URL.
			() => this.set_related_reports_dropdown(),
		]);
	}

	get_report_doc() {
		return frappe.model
			.with_doc("Report", this.report_name)
			.then((doc) => {
				this.report_doc = doc;
			})
			.then(() => frappe.model.with_doctype(this.report_doc?.ref_doctype));
	}

	get_report_settings() {
		return new Promise((resolve, reject) => {
			if (frappe.query_reports[this.report_name]) {
				this.report_settings = frappe.query_reports[this.report_name];
				resolve();
			} else {
				frappe
					.xcall("frappe.desk.query_report.get_script", {
						report_name: this.report_name,
					})
					.then((settings) => {
						frappe.dom.eval(settings.script);
						frappe.after_ajax(() => {
							this.report_settings = this.get_local_report_settings(
								settings.custom_report_name
							);
							this.report_settings.html_format = settings.html_format;
							this.report_settings.execution_time = settings.execution_time || 0;
							frappe.query_reports[this.report_name] = this.report_settings;

							if (this.report_doc.filters && !this.report_settings.filters) {
								// add configured filters
								this.report_settings.filters = this.report_doc.filters;
							}

							resolve();
						});
					})
					.catch(reject);
			}
		});
	}

	get_local_report_settings(custom_report_name) {
		let report_script_name =
			this.report_doc.report_type === "Custom Report"
				? custom_report_name
					? custom_report_name
					: this.report_doc.reference_report
				: this.report_name;
		return frappe.query_reports[report_script_name] || {};
	}

	setup_progress_bar() {
		let seconds_elapsed = 0;
		const execution_time = this.report_settings?.execution_time || 0;

		if (execution_time < 5) return;

		this.interval = setInterval(function () {
			seconds_elapsed += 1;
			frappe.show_progress(__("Preparing Report"), seconds_elapsed, execution_time);
		}, 1000);
	}

	refresh_filters_dependency() {
		this.filters.forEach((filter) => {
			filter.guardian_has_value = true;

			if (filter.df.depends_on) {
				filter.guardian_has_value = this.evaluate_depends_on_value(
					filter.df.depends_on,
					filter.df.label
				);

				if (filter.guardian_has_value) {
					if (filter.df.hidden_due_to_dependency) {
						filter.df.hidden_due_to_dependency = false;
						this.toggle_filter_display(filter.df.fieldname, false);
					}
				} else {
					if (!filter.df.hidden_due_to_dependency) {
						filter.df.hidden_due_to_dependency = true;
						this.toggle_filter_display(filter.df.fieldname, true);
						filter.set_value(filter.df.default || null);
					}
				}
			}
		});
	}

	evaluate_depends_on_value(expression, filter_label) {
		let out = null;
		let doc = this.get_filter_values();
		if (doc) {
			if (typeof expression === "boolean") {
				out = expression;
			} else if (expression.substr(0, 5) == "eval:") {
				try {
					out = frappe.utils.eval(expression.substr(5), { doc });
				} catch (e) {
					frappe.throw(
						__('Invalid "depends_on" expression set in filter {0}', [filter_label])
					);
				}
			} else {
				var value = doc[expression];
				if ($.isArray(value)) {
					out = !!value.length;
				} else {
					out = !!value;
				}
			}
		}
		return out;
	}

	setup_filters() {
		this.clear_filters();
		const { filters = [] } = this.report_settings;

		let filter_area = this.page.page_form;
		let compact_settings_area = filter_area;
		this.filters = [];
		if (this.report_settings.compact_filters) {
			this.page.wrapper.addClass("bo-report-compact");
			const settings = $(
				`<details class="bo-report-settings"><summary>${__("Settings")}</summary><div class="bo-report-settings-fields"></div></details>`
			).appendTo(filter_area);
			compact_settings_area = settings.find(".bo-report-settings-fields");
		}
		if (this.report_settings.separate_check_filters) this.setup_check_filter_area();
		this.filters = filters
			.map((df, index) => {
				if (df.fieldtype === "Break") return;
				let f;
				if (df.fieldtype === "Check" && this.check_filter_area) {
					f = this.page.add_field(df, this.check_filter_area);
				} else {
					f = this.page.add_field(df, df.compact ? compact_settings_area : filter_area);
				}
				if (df.default) {
					f.set_input(df.default);
				}

				if (df.get_query) f.get_query = df.get_query;
				if (df.on_change) f.on_change = df.on_change;

				df.onchange = () => {
					this.refresh_filters_dependency();

					let current_filters = this.get_filter_values();
					if (
						this.previous_filters &&
						JSON.stringify(this.previous_filters) === JSON.stringify(current_filters)
					) {
						// filter values have not changed
						return;
					}
					// clear previous_filters after 10 seconds, to allow refresh for new data
					this.previous_filters = current_filters;
					setTimeout(() => (this.previous_filters = null), 10000);

					if (f.on_change) {
						f.on_change(this);
					} else if (!this._no_refresh) {
						this.refresh(true);
					}
				};

				f = Object.assign(f, df);
				this.bo_label_filter(f, df);

				return f;
			})
			.filter(Boolean);
		this.bo_setup_filters_bar();
		if (this.report_settings.separate_check_filters) this.move_check_filter_area();
		if (this.report_settings.collapsible_filters) {
			this.filters_hidden = true;
			this.filter_row_length = this.get_filter_row_length();
			this.add_collapse_button();
			this.toggle_filter_visiblity();
		}
		this.refresh_filters_dependency();
		if (this.filters.length === 0) {
			// hide page form if no filters
			this.page.hide_form();
		} else {
			this.page.show_form();
		}
	}

	// beeone (T-3098): every filter of a report has a visible caption over its field. page.add_field builds the field
	// without a label (only_input) and leaves the caption to the placeholder, which is gone once a value is set.
	// A check box carries its own label; a Button and an HTML field have none.
	bo_label_filter(f, df) {
		if (!f || !f.wrapper || ["Check", "Button", "HTML"].includes(df.fieldtype)) return;
		const $wrapper = $(f.wrapper);
		if ($wrapper.children(".bo-filter-label").length) return;
		$("<label class='bo-filter-label'></label>")
			.text(__(df.label || df.fieldname, null, df.parent))
			.prependTo($wrapper);
		$wrapper.addClass("bo-has-label");
	}

	// beeone (T-3098): on a narrow screen (phone) the filters are folded into one line: the period, the company and
	// the button «Filters»; the table is seen at once. The same for every report (a report has no code of its own).
	bo_setup_filters_bar() {
		const form = this.page.page_form;
		if (!form || !form.length) return;
		form.siblings(".bo-filters-bar").remove();
		this.page.wrapper.addClass("bo-filters-fold").removeClass("bo-filters-open");
		this.$filters_bar = $(
			`<div class="bo-filters-bar">
				<span class="bo-filters-summary"></span>
				<button type="button" class="btn btn-default btn-xs bo-filters-toggle" aria-expanded="false">${__("Filters")}</button>
			</div>`
		).insertBefore(form);
		this.$filters_bar.find(".bo-filters-toggle").on("click", () => {
			const open = !this.page.wrapper.hasClass("bo-filters-open");
			this.page.wrapper.toggleClass("bo-filters-open", open);
			this.$filters_bar.find(".bo-filters-toggle").attr("aria-expanded", open ? "true" : "false");
			this.bo_fit_height();
		});
		this.bo_update_filters_summary();
	}

	// the summary line: the period (two dates as «from – to») and the first links of the filters
	bo_update_filters_summary() {
		if (!this.$filters_bar) return;
		const dates = [];
		const others = [];
		(this.filters || []).forEach((f) => {
			const type = f.df && f.df.fieldtype;
			const v = f.get_value && f.get_value();
			if (!v) return;
			if (type === "Date") dates.push(frappe.datetime.str_to_user(v));
			else if (type === "DateRange" && Array.isArray(v)) dates.push(v.map((d) => frappe.datetime.str_to_user(d)).join(" – "));
			else if (type === "Link") others.push((f.$input && f.$input.val()) || String(v)); // the title shown, not the id
		});
		const parts = [dates.slice(0, 2).join(" – "), ...others.slice(0, 2)].filter(Boolean);
		this.$filters_bar
			.find(".bo-filters-summary")
			.text(parts.join(" · ") || __("Filters"));
	}

	move_check_filter_area() {
		this.page.page_form.append(this.check_filter_area);
	}

	setup_check_filter_area() {
		let check_filter_area = "<div class='check-filter-area'> </div>";
		this.page.page_form.append(check_filter_area);
		this.check_filter_area = this.page.page_form.find(".check-filter-area");
	}

	get_filter_row_length() {
		let max_width = document.documentElement.clientWidth;
		let all_filters_position = this.filters.map((f) => f.wrapper.getBoundingClientRect().x);
		let closest_width = all_filters_position.reduce(function (prev, curr) {
			return Math.abs(curr - max_width) < Math.abs(prev - max_width) ? curr : prev;
		});
		return all_filters_position.indexOf(closest_width) + 1;
	}

	toggle_filter_visiblity() {
		let icon_name;
		if (this.filters_hidden) {
			for (let i = this.filter_row_length; i < this.filters.length; i++) {
				$(this.filters[i].wrapper).addClass("hidden");
			}
			this.check_filter_area && this.check_filter_area.css("display", "none");
			this.filters_hidden = false;
			icon_name = "chevron-down";
		} else {
			for (let i = this.filter_row_length; i < this.filters.length; i++) {
				$(this.filters[i].wrapper).removeClass("hidden");
			}
			this.check_filter_area.css("display", "flex");
			this.filters_hidden = true;
			icon_name = "chevron-up";
		}
		this.$collapse_button.find("use").attr("href", `#icon-${icon_name}`);
	}

	add_collapse_button() {
		const me = this;
		let filter_no = this.filter_row_length - 1;
		if (this.filters[filter_no]) {
			this.$collapse_button = $(`<div>${frappe.utils.icon("chevron-down", "md")}</div>`);
			$(this.filters[filter_no].wrapper).append(this.$collapse_button);
			$(this.filters[filter_no].wrapper).css("display", "flex");
			$(this.filters[filter_no].wrapper).css("align-items", "center");
			$(this.filters[filter_no].wrapper).css("gap", "5px");
			this.handle_filter_styles($(this.filters[filter_no].wrapper));
			this.$collapse_button.on("click", function () {
				me.toggle_filter_visiblity();
			});
			this.$collapse_button.css("cursor", "pointer");
		}
	}
	handle_filter_styles(wrapper) {
		if (wrapper.find("select")) {
			wrapper.find(".select-icon").css("left", wrapper.find("select").width() + 18 + "px");
		}

		if (wrapper.find(".multiselect-list")) {
			wrapper.find(".multiselect-list").css("flex", "1 0");
		}
	}

	set_filters(filters) {
		this.filters.map((f) => {
			if (f.fieldtype == "MultiSelectList") {
				f.set_value(filters[f.fieldname]);
			} else {
				f.set_input(filters[f.fieldname]);
			}
		});
	}

	set_route_filters(route_options) {
		if (!route_options) route_options = frappe.route_options;

		if (route_options) {
			const fields = Object.keys(route_options);

			const filters_to_set = this.filters.filter((f) => fields.includes(f.df.fieldname));
			this.prepared_report_name = route_options.prepared_report_name;

			const promises = filters_to_set.map((f) => {
				return async () => {
					let value = route_options[f.df.fieldname];
					if (typeof value === "string" && value[0] === "[") {
						// multiselect array
						value = JSON.parse(value);
					}
					await f.set_value(value);
				};
			});
			promises.push(() => {
				frappe.route_options = null;
			});

			this.ignore_prepared_report = route_options["ignore_prepared_report"] || false;

			return frappe.run_serially(promises);
		}
	}

	clear_filters() {
		this.page.clear_fields();
	}

	refresh(have_filters_changed) {
        // Missing required filters are a normal state when a report opens.
        // Display guidance without throwing an unhandled browser exception.
        // An empty list (MultiSelect, MultiSelectList, Table MultiSelect) is a missing value too.
        const is_empty = (value) => !value || (Array.isArray(value) && !value.length);
        if (!this.prepared_report_name && (this.filters || []).some(
            (f) => (f.df.reqd || f.df.mandatory) && is_empty(f.get_value())
        )) {
            this.is_loading = false;
            this.hide_loading_screen();
            this.toggle_report(false);
            this.toggle_message(true, __("Please set filters"));
            return Promise.resolve();
        }
		this.toggle_message(true);
		this.toggle_report(false);
		let filters = this.get_filter_values(!this.prepared_report_name);

		// for custom reports,
		// are_default_filters is true if the filters haven't been modified and for all filters,
		// the filter value is the default value or there's no default value for the filter and the current value is empty.
		// are_default_filters is false otherwise.

		let are_default_filters = this.filters
			.map((filter) => {
				return (
					!have_filters_changed &&
					(filter.default === filter.value || (!filter.default && !filter.value))
				);
			})
			.every((res) => res === true);

		this.show_loading_screen();

		// only one refresh at a time
		if (this.last_ajax) {
			this.last_ajax.abort();
		}

		if (this.prepared_report_name) {
			filters.prepared_report_name = this.prepared_report_name;
		}

		return new Promise((resolve) => {
			const js_filters = (frappe.query_reports[this.report_name]?.filters || [])
				.filter(
					(filter) => filter.fieldtype === "Link" && filters[filter.fieldname] !== ""
				)
				.map(({ fieldname, fieldtype, options }) => ({ fieldname, fieldtype, options }));

			this.last_ajax = frappe.call({
				method: "frappe.desk.query_report.run",
				type: "GET",
				args: {
					report_name: this.report_name,
					filters: filters,
					ignore_prepared_report: this.ignore_prepared_report,
					is_tree: this.report_settings.tree,
					parent_field: this.report_settings.parent_field,
					are_default_filters: are_default_filters,
					js_filters: js_filters,
				},
				callback: resolve,
				always: () => this.page.btn_secondary.prop("disabled", false),
			});
		})
			.then((r) => {
				let data = r.message;
				this.hide_status();
				clearInterval(this.interval);
				clearInterval(this.stale_report_interval);
				this.snapshot_report = data.snapshot_report;
				this.snapshot_at = data.snapshot_at;
				this.refreshed_at = frappe.datetime.now_datetime();
				this.execution_time = data.execution_time || 0.1;

				const check_if_report_is_stale = () => {
					let generated_at =
						this.prepared_report && this.prepared_report_document
							? this.prepared_report_document.report_end_time
							: this.refreshed_at;
					let pretty_diff = frappe.datetime.comment_when(generated_at);
					const days_old = frappe.datetime.get_day_diff(
						frappe.datetime.now_datetime(),
						generated_at
					);
					const minutes_old = frappe.datetime.get_minute_diff(
						frappe.datetime.now_datetime(),
						generated_at
					);
					if (days_old > 1) {
						pretty_diff = `<span style="color:var(--red-600)">${pretty_diff}</span>`;
					}
					if (minutes_old >= 1) {
						this.show_status(`
						<div class="indicator orange pl-1">
							<span>
								${__("This report was generated {0}.", [pretty_diff])}
							</span>
						</div>
					`);
					}
				};

				if (this.snapshot_report) {
					if (data.result.length > 0) {
						let diff = frappe.datetime.comment_when(this.snapshot_at);
						let pretty_diff = `<span style="color:var(--red-600)">${diff}</span>`;
						this.show_status(`
						<div class="indicator orange pl-1">
							<span>
								${__("This is a snapshot report generated {0}.", [pretty_diff])}
							</span>
						</div>
					`);
					}
				} else {
					this.stale_report_interval = setInterval(check_if_report_is_stale, 60000);
				}

				if (data.custom_filters) {
					this.set_filters(data.custom_filters);
					this.previous_filters = data.custom_filters;
				}

				if (data.prepared_report) {
					this.prepared_report = true;
					this.prepared_report_document = data.doc;
					// If query_string contains prepared_report_name then set filters
					// to match the mentioned prepared report doc and disable editing
					if (this.prepared_report_name) {
						const filters_from_report = JSON.parse(data.doc.filters);
						Object.values(this.filters).forEach(function (field) {
							if (filters_from_report[field.fieldname]) {
								field.set_input(filters_from_report[field.fieldname]);
							}
							if (field.input) {
								field.input.disabled = true;
							}
						});
					}
					this.add_prepared_report_buttons(data.doc);
					check_if_report_is_stale();
				}

				if (data.report_summary) {
					this.$summary.empty();
					this.render_summary(data.report_summary);
				}

				if (data.message && !data.prepared_report) this.show_report_message(data.message);

				this.toggle_message(false);
				if (data.result && data.result.length) {
					this.prepare_report_data(data);
					this.chart_options = this.get_chart_options(data);

					this.destroy_chart();
					if (this.chart_options) {
						this.render_chart(this.chart_options);
					} else {
						this.destroy_chart();
						if (this.chart_fields) {
							this.chart_options = frappe.report_utils.make_chart_options(
								this.columns,
								this.raw_data,
								this.chart_fields
							);
							this.chart_options && this.render_chart(this.chart_options);
						}
					}
					this.render_datatable();
					this.add_chart_buttons_to_toolbar(true);
					this.add_card_button_to_toolbar();
					this.toggle_print_buttons(true);
					this.$report.show();
				} else {
					this.data = [];
					this.toggle_nothing_to_show(true);
					this.add_chart_buttons_to_toolbar(false);
					this.toggle_print_buttons(false);
				}

				this.show_footer_message();
				frappe.hide_progress();
			})
			.finally(() => {
				this.hide_loading_screen();
				this.update_url_with_filters();
				this.report_settings.after_refresh?.(this);
			});
	}

	render_summary(data) {
		data.forEach((summary) => {
			frappe.utils.build_summary_item(summary).appendTo(this.$summary);
		});

		this.$summary.show();
	}

	get_query_params() {
		const query_string = frappe.utils.get_query_string(frappe.get_route_str());
		return frappe.utils.get_query_params(query_string);
	}

	add_prepared_report_buttons(doc) {
		if (doc && frappe.model.can_read("Prepared Report")) {
			this.page.add_inner_button(
				__("Download Report"),
				function () {
					window.open(
						frappe.urllib.get_full_url(
							"/api/method/frappe.core.doctype.prepared_report.prepared_report.download_attachment?" +
								"dn=" +
								encodeURIComponent(doc.name)
						)
					);
				},
				__("Actions")
			);
		}

		// Three cases
		// 1. First time with given filters, no data.
		// 2. Showing data from specific report
		// 3. Showing data from an old report without specific report name
		this.primary_action_map = {
			New: {
				label: __("Generate New Report"),
				click: () => {
					this.show_warning_or_generate_report();
				},
			},
			Edit: {
				label: __("Edit"),
				click: () => {
					this.prepared_report_name = null;
					Object.values(this.filters).forEach((field) => {
						if (field.input) {
							field.df.read_only = false;
							field.refresh();
						}
					});
					this.add_prepared_report_buttons(this.prepared_report_document);
				},
			},
			Rebuild: {
				label: __("Rebuild"),
				click: () => {
					this.show_warning_or_generate_report();
				},
			},
		};

		let prepared_report_action = "New";
		if (this.prepared_report_name) {
			prepared_report_action = "Edit";
		} else if (doc) {
			prepared_report_action = "Rebuild";
		}

		let primary_action = this.primary_action_map[prepared_report_action];

		if (!this.primary_button || this.primary_button.text() !== primary_action.label) {
			this.primary_button = this.page.set_primary_action(
				primary_action.label,
				primary_action.click
			);
		}
	}

	toggle_primary_button_disabled(disable) {
		this.primary_button.prop("disabled", disable);
	}

	show_warning_or_generate_report() {
		frappe
			.xcall(
				"frappe.core.doctype.prepared_report.prepared_report.get_reports_in_queued_state",
				{
					filters: this.get_filter_values(),
					report_name: this.report_name,
				}
			)
			.then((reports) => {
				this.queued_prepared_reports = reports;

				if (reports.length) {
					const message = this.get_queued_prepared_reports_warning_message(reports);
					this.prepared_report_dialog = frappe.warn(
						__("Reports already in Queue"),
						message,
						() => this.generate_background_report(),
						__("Proceed Anyway"),
						true
					);

					this.prepared_report_dialog.footer.prepend(`
					<button type="button" class="btn btn-sm btn-default pull-left" data-action="delete_old_queued_reports">
						${__("Delete and Generate New")}
					</button>`);

					frappe.utils.bind_actions_with_object(
						this.prepared_report_dialog.wrapper,
						this
					);
				} else {
					this.generate_background_report();
				}
			});
	}

	get_queued_prepared_reports_warning_message(reports) {
		const route = `/desk/List/Prepared Report/List?status=Queued&report_name=${this.report_name}`;
		const report_link_html =
			reports.length == 1
				? `<a class="underline" href="${route}">${__("1 Report")}</a>`
				: `<a class="underline" href="${route}">${__("{0} Reports", [
						reports.length,
				  ])}</a>`;

		const no_of_reports_html =
			reports.length == 1
				? `${__("There is {0} with the same filters already in the queue:", [
						report_link_html,
				  ])}`
				: `${__("There are {0} with the same filters already in the queue:", [
						report_link_html,
				  ])}`;

		let warning_message = `
			<p>
				${__("Are you sure you want to generate a new report?")}
				${no_of_reports_html}
			</p>`;

		let get_item_html = (item) =>
			`<a class="underline" href="/desk/prepared-report/${item.name}">${item.name}</a>`;

		warning_message += reports.map(get_item_html).join(", ");

		return warning_message;
	}

	delete_old_queued_reports() {
		this.prepared_report_dialog.hide();
		frappe
			.xcall("frappe.core.doctype.prepared_report.prepared_report.delete_prepared_reports", {
				reports: this.queued_prepared_reports,
			})
			.then(() => this.generate_background_report());
	}

	generate_background_report() {
		this.toggle_primary_button_disabled(true);
		let mandatory = this.filters.filter((f) => f.df.reqd);
		let missing_mandatory = mandatory.filter((f) => !f.get_value());
		if (!missing_mandatory.length) {
			let filters = this.get_filter_values(true);
			return new Promise((resolve) =>
				frappe.call({
					method: "frappe.core.doctype.prepared_report.prepared_report.make_prepared_report",
					args: {
						report_name: this.report_name,
						filters: filters,
					},
					callback: resolve,
				})
			).then((r) => {
				const data = r.message;
				// Rememeber the name of Prepared Report doc
				this.prepared_report_doc_name = data.name;
				let alert_message =
					`<a href='/desk/prepared-report/${data.name}'>` +
					__("Report initiated, click to view status") +
					`</a>`;
				frappe.show_alert({ message: alert_message, indicator: "orange" }, 10);
				this.toggle_nothing_to_show(true);
			});
		}
	}

	prepare_report_data(data) {
		this.raw_data = data;
		this.columns = this.prepare_columns(data.columns);
		this.custom_columns = [];
		this.data = this.prepare_data(data.result);
		this.linked_doctypes = this.get_linked_doctypes();
		this.tree_report = this.data.some((d) => "indent" in d);
		// beeone: depth of the tree, the shades of the levels follow it
		this.bo_tree_depth = this.tree_report ? frappe.beeone_report_tones.depth(this.data) : 1;
		// beeone: the first data column (after a checkbox column) carries the bar of a group row
		const bo_options = this.report_settings?.get_datatable_options?.({});
		this.bo_lead_col = bo_options && bo_options.checkboxColumn ? 1 : 0;
		this.bo_levels = this.bo_hierarchy_levels();
	}

	// beeone: the grouping of 1C. The leading group columns of a tree report (one per level) become one hierarchy
	// column: a row shows only the value of its own level, under the header "Level 1 / Level 2 / ...".
	bo_hierarchy_levels() {
		if (!this.tree_report || this.bo_tree_depth < 2) return null;
		// the fields of the dimensions the user added (tab «Колонки») are never a level
		const levels = this.columns.filter((c) => !c.hidden && !c.bo_dimension).slice(0, this.bo_tree_depth);
		const numeric = frappe.beeone_report_tones.NUMERIC;
		if (levels.length < 2 || levels.some((c) => numeric.includes(c.fieldtype) || c.bo_stack)) return null;
		// a column per level only when the first one holds the upper level alone; a report that writes every level
		// to one group column (its deeper rows have the first column filled) keeps its columns as they are
		const first = levels[0].fieldname;
		const empty = (v) => v === null || v === undefined || v === "";
		if (this.data.some((row) => cint(row.indent) > 0 && !empty(row[first]))) return null;
		return levels;
	}

	bo_datatable_columns(columns) {
		const levels = this.bo_levels;
		if (!levels) return columns;
		const names = new Set(levels.map((c) => c.fieldname));
		const level_of = (data) => levels[Math.min(cint(data && data.indent), levels.length - 1)];
		for (const row of this.data) {
			const col = level_of(row);
			row._bo_group = row[col.fieldname];
		}
		const hierarchy = {
			id: "_bo_group",
			fieldname: "_bo_group",
			fieldtype: "Data",
			name: levels.map((c) => c.name).join(" / "),
			label: levels.map((c) => c.label).join(" / "),
			width: Math.max(240, ...levels.map((c) => c.width || 0)),
			editable: false,
			sticky: true,
			format: (value, row, column, data, filter) => {
				const col = level_of(data);
				// a report may give a level the title to show: "<field>_title" (a document as "<kind> <number> від <date>")
				const title = data && data[col.fieldname + "_title"];
				if (title) return col.format(title, row, { ...col, fieldtype: "Data", options: null }, data, filter);
				return col.format(data ? data[col.fieldname] : value, row, col, data, filter);
			},
		};
		return [hierarchy, ...columns.filter((c) => !names.has(c.fieldname))];
	}

	// beeone: the header stays on top: the body scrolls in its own area that ends at the bottom of the window
	bo_fit_height() {
		const $scroll = this.$report.find(".dt-scrollable");
		if (!$scroll.length) return;
		const area = this.$report.closest(".bo-win-body")[0];
		const bottom = area ? area.getBoundingClientRect().bottom : window.innerHeight;
		const top = $scroll[0].getBoundingClientRect().top;
		const footer = (this.$report_footer && this.$report_footer.outerHeight(true)) || 0;
		const room = Math.max(160, Math.floor(bottom - top - footer - 16));
		// The body scrolls in its own box: as high as its rows, at most the room left (T-2810 follow-up). The height is
		// left to the browser (auto) and only capped: a group opened or closed by its toggle, the level buttons or a
		// re-render change the rows without a refit, and a height counted from the rows kept the box of the collapsed
		// tree (Платіжний календар: 60 rows scrolled in 203 px with half the window empty). The library hides the scroll
		// bar of a body its rows fitted in (Style.setBodyStyle): auto brings it back for a body capped lower.
		const css = { height: "auto", "max-height": room + "px", "overflow-y": "auto" };
		// the library gave the body the width of the window at the first render: a window made larger (maximized)
		// would keep the columns past it hidden. The rows are as wide as their columns.
		const wrapper = this.datatable && this.datatable.datatableWrapper;
		if (wrapper) {
			const columns = this.datatable.getColumns();
			const row_width = columns.reduce((sum, c) => sum + (cint(c.width) || 0) + 1, 1);
			css.width = Math.min(wrapper.clientWidth, row_width + 10) + "px";
		}
		$scroll.css(css);
	}

	// beeone: the upper tier of the header: a band over the columns that share `bo_band` (the parts of a resource,
	// «Сальдо на початок періоду» over «Дебет» | «Кредит»); a column without a band takes both rows of the header, as a
	// merged cell of 1C (its label is drawn over the lower cell, the cell keeps its menu and the resize handle)
	bo_render_bands() {
		const header = this.$report.find(".dt-header")[0];
		if (!header || !this.datatable) return;
		$(header).find(".bo-band-row").remove();
		const cells = $(header).find(".dt-row-header .dt-cell--header").toArray();
		const columns = this.datatable.getColumns();
		if (!columns.some((c) => c.bo_band)) return;
		const band = $(`<div class="bo-band-row"></div>`);
		const spans = [];
		let run = null;
		cells.forEach((cell, i) => {
			const column = columns[i] || {};
			const label = column.bo_band || "";
			const width = cell.getBoundingClientRect().width;
			if (run && run.label === label && label) {
				run.width += width;
			} else {
				run = { label, width, sticky: column.sticky };
				band.append((run.el = $(`<div class="bo-band"></div>`)));
				if (run.sticky) run.el.addClass("bo-band--sticky");
				if (!label) {
					const text = column.focusable === false ? "" : column.content || column.name || column.label || "";
					run.el.addClass("bo-band--span").text(text);
					spans.push({ el: run.el, cell });
				}
			}
			run.el.css("width", run.width + "px");
			if (label) run.el.text(label);
		});
		$(header).prepend(band);
		// the merged cell covers the band row and the lower cell
		const tier = band[0].getBoundingClientRect().height;
		spans.forEach(({ el, cell }) => {
			const low = cell.getBoundingClientRect().height;
			el.css({ height: tier + low + "px", "margin-bottom": -low + "px" });
		});
		$(header).addClass("bo-banded");
		// a column resized by the user: the bands follow the widths of the cells
		const row = $(header).find(".dt-row-header")[0];
		if (row && window.ResizeObserver && this.bo_band_row !== row) {
			this.bo_band_row = row;
			if (this.bo_band_observer) this.bo_band_observer.disconnect();
			const redraw = frappe.utils.debounce(() => this.bo_render_bands(), 60);
			this.bo_band_observer = new ResizeObserver(redraw);
			cells.forEach((cell) => this.bo_band_observer.observe(cell));
		}
	}

	bo_after_render() {
		this.$report.addClass("bo-report");
		this.page.wrapper.addClass("bo-report-page");
		this.bo_render_bands();
		this.bo_update_filters_summary();
		this.bo_fit_height();
		// Every change of the rows in view goes through the body renderer, which puts the rows into the body anew: a
		// group opened or closed (its toggle, the keyboard), the level buttons, «Розгорнути / Згорнути все», sorting.
		// The body is fitted to the rows then, before the frame is painted (T-2810: «Згорнути все» and «Розгорнути
		// все» left the height of the collapsed tree, and the rows scrolled in a box half the window high).
		const body = this.datatable && this.datatable.bodyScrollable;
		if (body && window.MutationObserver && this.bo_body !== body) {
			this.bo_body = body;
			if (this.bo_body_observer) this.bo_body_observer.disconnect();
			let frame = 0;
			this.bo_body_observer = new MutationObserver(() => {
				if (frame) return;
				frame = requestAnimationFrame(() => {
					frame = 0;
					if (body.isConnected) this.bo_fit_height();
				});
			});
			this.bo_body_observer.observe(body, { childList: true });
		}
		if (!this.bo_resize) {
			// the page settles after the render: the window size, the filters, the summary, the chart and the messages
			// over the table (a report draws its own band there later, payment_calendar_report.js) move the table
			this.bo_resize = frappe.utils.debounce(() => this.bo_fit_height(), 100);
			$(window).on("resize", this.bo_resize);
			if (window.ResizeObserver) {
				const observer = new ResizeObserver(this.bo_resize);
				const area = this.$report.closest(".bo-win-body")[0];
				const page_body = this.page.main.closest(".page-body")[0];
				[area, page_body, this.page.main[0]].forEach((el) => el && observer.observe(el));
			}
		}
		setTimeout(() => this.bo_fit_height(), 300);
	}

	// beeone: «Звіт містить N рядків...»: «Показати все» draws the report, «Змінити відбір» leaves it undrawn and
	// takes the user to the filters
	bo_ask_big_report(count) {
		const data = this.data;
		if (this.datatable) {
			this.datatable.destroy();
			this.datatable = null;
		}
		this.$report.hide();
		const $box = $(`<div class="bo-big-report">
			<div class="bo-big-report-text"></div>
			<div class="bo-big-report-actions">
				<button type="button" class="btn btn-sm btn-primary bo-big-report-all"></button>
				<button type="button" class="btn btn-sm btn-default bo-big-report-filters"></button>
			</div>
		</div>`);
		$box.find(".bo-big-report-text").text(
			__("The report has {0} rows, it may be slow. Narrow the filters or continue.", [
				format_number(count, null, 0),
			])
		);
		$box.find(".bo-big-report-all").text(__("Show All"));
		$box.find(".bo-big-report-filters").text(__("Change Filters"));
		this.toggle_message(true, $box);
		$box.on("click", ".bo-big-report-all", () => {
			this.bo_big_confirmed = data;
			this.toggle_message(false);
			this.render_datatable();
		});
		$box.on("click", ".bo-big-report-filters", () => {
			const $first = this.page.page_form.find("input:visible, select:visible").first();
			if ($first.length) $first.trigger("focus");
		});
	}

	render_datatable() {
		let data = this.data;
		let columns = this.bo_datatable_columns(this.columns.filter((col) => !col.hidden));

		if (this.report_doc?.ref_doctype) {
			columns = this.update_masked_fields_in_columns(columns, this.report_doc?.ref_doctype);
		}

		if (data.length > (cint(frappe.boot.sysdefaults.max_report_rows) || 100000)) {
			let msg = __(
				"This report contains {0} rows and is too big to display in browser, you can {1} this report instead.",
				[cstr(format_number(data.length, null, 0)).bold(), __("export").bold()]
			);

			if (this.datatable) {
				this.datatable.destroy();
				this.datatable = null;
			}

			this.toggle_message(true, `${frappe.utils.icon("triangle-alert")} ${msg}`);
			return;
		}

		// beeone: a report draws all its rows (ui/datatable.js): a very big one asks first (T-2781)
		if (data.length >= BIG_REPORT_ROWS && this.bo_big_confirmed !== data) {
			this.bo_ask_big_report(data.length);
			return;
		}

		if (this.raw_data.add_total_row && !this.report_settings.tree) {
			data = data.slice();
			data.splice(-1, 1);
		}

		// beeone: the table draws all its rows (ui/datatable.js): the rows of the last render go before show() reads
		// the styles, or it restyles thousands of rows that are replaced right after
		if (this.datatable && this.datatable.bodyScrollable) this.datatable.bodyScrollable.textContent = "";
		this.$report.show();
		// beeone: resources «one under another» need a line of the row for every part of a resource
		const bo_lines = Math.max(1, ...columns.map((c) => (c.bo_stack ? c.bo_stack.length : 1)));
		const bo_cell_height = 22 + 17 * (bo_lines - 1);
		// a row of several lines: a long text wraps onto them instead of being cut (user 2026-11-26)
		this.$report.toggleClass("bo-wrap", bo_lines > 1);
		if (
			this.datatable &&
			this.datatable.options &&
			this.datatable.options.showTotalRow === this.raw_data.add_total_row &&
			this.datatable.options.cellHeight === bo_cell_height
		) {
			this.datatable.options.treeView = this.tree_report;
			this.datatable.refresh(data, columns);
		} else {
			let datatable_options = {
				columns: columns,
				data: data,
				// beeone: a compact report as in 1C: no row numbers and no filter row
				inlineFilters: false,
				serialNoColumn: false,
				language: frappe.boot.lang,
				translations: frappe.utils.datatable.get_translations(),
				treeView: this.tree_report,
				layout: "fixed",
				cellHeight: bo_cell_height,
				showTotalRow: this.raw_data.add_total_row && !this.report_settings.tree,
				direction: frappe.utils.is_rtl() ? "rtl" : "ltr",
				hooks: {
					columnTotal: frappe.utils.report_column_total,
				},
			};

			if (this.report_settings.get_datatable_options) {
				datatable_options = this.report_settings.get_datatable_options(datatable_options);
			}
			this.datatable = new window.DataTable(this.$report[0], datatable_options);
			// a window closed while the table is still laying out removes the <style> of the table: its deferred
			// column styles then have no stylesheet to write to and are dropped instead of throwing
			const style = this.datatable.style;
			if (style && !style.__guarded) {
				for (const method of ["setStyle", "removeStyle"]) {
					const original = style[method] && style[method].bind(style);
					if (original) style[method] = (...args) => (style.styleEl && style.styleEl.sheet ? original(...args) : undefined);
				}
				style.__guarded = true;
			}
		}

		if (typeof this.report_settings.initial_depth == "number") {
			this.datatable.rowmanager.setTreeDepth(this.report_settings.initial_depth);
		}
		if (this.report_settings.after_datatable_render) {
			this.report_settings.after_datatable_render(this.datatable);
		}
		this.bo_after_render();

		this.setup_link_side_panel();
	}

	// Preview Link cells in the side panel.
	setup_link_side_panel() {
		this.$report
			.off("click.side-panel")
			.on("click.side-panel", "a[data-doctype][data-name]", (e) => {
				frappe.ui.handle_link_cell_click(e, this.datatable);
			});
	}

	update_masked_fields_in_columns(columns) {
		const masked_fields = frappe.get_meta(this.report_doc?.ref_doctype).masked_fields;

		return columns.map((col) => {
			if (masked_fields.includes(col.fieldname)) {
				return {
					...col,
					fieldtype: "Data",
					options: [],
				};
			}
			return col;
		});
	}

	show_loading_screen() {
		const loading_state = `<div class="msg-box no-border">
			<svg class="icon icon-xl mb-4" style="stroke: var(--text-light);">
				<use href="#icon-table"></use>
			</svg>
			<p>${__("Loading")}...</p>
		</div>`;

		this.$loading.find("div").html(loading_state);
		this.$report.hide();
		this.$loading.show();
	}

	hide_loading_screen() {
		this.$loading.hide();
	}

	get_chart_options(data) {
		let options = this.report_settings.get_chart_data
			? this.report_settings.get_chart_data(data.columns, data.result)
			: data.chart
			? data.chart
			: undefined;

		if (!(options && options.data && options.data.labels && options.data.labels.length > 0))
			return;

		if (options.fieldtype) {
			options.tooltipOptions = {
				formatTooltipY: (d) =>
					frappe.format(
						d,
						{
							fieldtype: options.fieldtype,
							options: options.options,
						},
						options.options,
						options
					),
			};
		}
		options.axisOptions = {
			shortenYAxisNumbers: 1,
			numberFormatter: frappe.utils.format_chart_axis_number,
		};
		options.height = 280;
		return options;
	}

	destroy_chart() {
		if (this.chart && typeof this.chart.destroy === "function") {
			try {
				this.chart.destroy();
			} catch (e) {
				// ignore
			}
		}
		this.chart = null;
		this.$chart.empty();
	}

	render_chart(options) {
		if (window.frappe && frappe.Chart && frappe.Chart.prototype && !frappe.Chart.prototype._makeChartArea_safe) {
			const orig = frappe.Chart.prototype.makeChartArea;
			frappe.Chart.prototype.makeChartArea = function() {
				if (this.svg && this.container && this.svg.parentNode !== this.container) {
					this.svg = null;
				}
				return orig.apply(this, arguments);
			};
			frappe.Chart.prototype._makeChartArea_safe = true;
		}
		this.destroy_chart();
		this.$chart.show();
		this.chart = new frappe.Chart(this.$chart[0], options);
	}

	open_create_chart_dialog() {
		const me = this;
		let field_options = frappe.report_utils.get_field_options_from_report(
			this.columns,
			this.raw_data
		);

		function set_chart_values(values) {
			values.y_fields = [];
			values.colors = [];
			if (values.y_axis_fields) {
				values.y_axis_fields.map((f) => {
					values.y_fields.push(f.y_field);
					values.colors.push(f.color);
				});
			}

			values.y_fields = values.y_fields.map((d) => d.trim()).filter(Boolean);

			return values;
		}

		function preview_chart() {
			const wrapper = $(dialog.fields_dict["chart_preview"].wrapper);
			let values = dialog.get_values(true);
			values = set_chart_values(values);

			if (values.x_field && values.y_fields.length) {
				let options = frappe.report_utils.make_chart_options(
					me.columns,
					me.raw_data,
					values
				);
				me.chart_fields = values;
				wrapper.empty();
				new frappe.Chart(wrapper[0], options);
				wrapper.find(".chart-container .title, .chart-container .sub-title").hide();
				wrapper.show();

				dialog.fields_dict["create_dashoard_chart"].df.hidden = 0;
				dialog.refresh();
			} else {
				wrapper[0].innerHTML = `<div class="flex justify-center align-center text-muted" style="height: 120px; display: flex;">
					<div>${__("Please select X and Y fields")}</div>
				</div>`;
			}
		}

		const dialog = new frappe.ui.Dialog({
			title: __("Create Chart"),
			fields: [
				{
					fieldname: "x_field",
					label: "X Field",
					fieldtype: "Select",
					default: me.chart_fields ? me.chart_fields.x_field : null,
					options: field_options.non_numeric_fields,
				},
				{
					fieldname: "cb_1",
					fieldtype: "Column Break",
				},
				{
					fieldname: "chart_type",
					label: "Type of Chart",
					fieldtype: "Select",
					options: ["Bar", "Line", "Percentage", "Pie", "Donut"],
					default: me.chart_fields ? me.chart_fields.chart_type : "Bar",
				},
				{
					fieldname: "sb_1",
					fieldtype: "Section Break",
					label: "Y Axis",
				},
				{
					fieldname: "y_axis_fields",
					fieldtype: "Table",
					fields: [
						{
							fieldtype: "Select",
							fieldname: "y_field",
							name: "y_field",
							label: __("Y Field"),
							options: field_options.numeric_fields,
							in_list_view: 1,
						},
						{
							fieldtype: "Color",
							fieldname: "color",
							name: "color",
							label: __("Color"),
							in_list_view: 1,
						},
					],
				},
				{
					fieldname: "preview_chart_button",
					fieldtype: "Button",
					label: "Preview Chart",
					click: preview_chart,
				},
				{
					fieldname: "sb_2",
					fieldtype: "Section Break",
					label: "Chart Preview",
				},
				{
					fieldname: "chart_preview",
					label: "Chart Preview",
					fieldtype: "HTML",
				},
				{
					fieldname: "create_dashoard_chart",
					label: "Add Chart to Dashboard",
					fieldtype: "Button",
					hidden: 1,
					click: () => {
						dialog.hide();
						this.add_chart_to_dashboard();
					},
				},
			],
			primary_action_label: __("Create"),
			primary_action: (values) => {
				values = set_chart_values(values);

				let options = frappe.report_utils.make_chart_options(
					this.columns,
					this.raw_data,
					values
				);
				me.chart_fields = values;

				let x_field_label = field_options.numeric_fields.filter(
					(field) => field.value == values.y_fields[0]
				)[0].label;
				let y_field_label = field_options.non_numeric_fields.filter(
					(field) => field.value == values.x_field
				)[0].label;

				options.title = __("{0}: {1} vs {2}", [
					this.report_name,
					x_field_label,
					y_field_label,
				]);

				this.render_chart(options);
				this.add_chart_buttons_to_toolbar(true);

				dialog.hide();
			},
		});

		dialog.show();

		// load preview after dialog animation
		setTimeout(preview_chart, 500);
	}

	prepare_columns(columns) {
		return columns.map((column) => {
			column = frappe.report_utils.prepare_field_from_column(column);

			const format_cell = (value, row, column, data) => {
				// beeone: the footer total and the total row get their own style
				const bo_total = !data || !!data.is_total_row;
				if (column.isHeader && !data && this.data) {
					// totalRow doesn't have a data object
					// proxy it using the first data object
					// applied to Float, Currency fields, needed only for currency formatting.
					// make first data column have value 'Total'
					// beeone: no row number column
					let index = 0;

					if (this.report_settings.get_datatable_options) {
						let datatable = this.report_settings.get_datatable_options({});
						if (datatable && datatable.checkboxColumn) index = 1;
					}

					if (column.colIndex === index && !value) {
						value = __("Total");
						column = { fieldtype: "Data" }; // avoid type issues for value if Date column
					} else if (["Currency", "Float"].includes(column.fieldtype)) {
						// proxy for currency and float
						data = this.data[0];
					}
				}
				// beeone: tone of the hierarchy level and red negatives (WCAG AA palette)
				const tones = frappe.beeone_report_tones;
				// beeone: as in 1C, a zero is an empty cell and a sum has no currency sign
				const as_text = (value, column) => {
					const numeric = tones.NUMERIC.includes(column.fieldtype);
					const shown =
						column.fieldtype === "Currency"
							? { ...column, fieldtype: "Float", precision: column.precision || 2 }
							: column;
					return numeric && !flt(value)
						? ""
						: frappe.format(value, shown, { for_print: false, always_show_decimals: true }, data);
				};
				// beeone: resources «one under another»: the parts of the resource, one line each
				// (the datatable takes an array value for a cell object, so the parts are read from the row)
				const parts = column.bo_stack && data && !bo_total ? column.bo_stack.map((p) => data[p.fieldname]) : null;
				const stack = parts ? column.bo_stack : null;
				let lines = stack ? stack.map((part, i) => as_text(parts[i], part)) : null;
				if (lines && column.bo_trim_stack) {
					// T-3098: the lines after the last filled one are dropped (the row is as high as its filled lines)
					let last = lines.length;
					while (last > 0 && lines[last - 1] === "") last--;
					lines = lines.slice(0, last);
				}
				// a resource with all its parts empty is an empty cell: no elements for lines with nothing in them
				const text = !stack
					? as_text(value, column)
					: lines.some((line) => line !== "")
					? `<span class="bo-stack">${lines
							.map((line, i) => {
								const negative = tones.is_negative(parts[i], stack[i].fieldtype);
								return `<span class="bo-stack-line${negative ? " bo-rt-neg" : ""}">${line}</span>`;
							})
							.join("")}</span>`
					: "";
				const level = data && !bo_total ? cint(data.indent) : 0;
				return tones.wrap(text, {
					step: bo_total ? 0 : tones.step(data && data.indent, this.bo_tree_depth || 1),
					total: bo_total,
					negative: !stack && tones.is_negative(value, column.fieldtype),
					group: !bo_total && this.tree_report && level < (this.bo_tree_depth || 1) - 1,
					lead: column.colIndex === (this.bo_lead_col || 0),
				});
			};

			let compareFn = null;
			if (column.fieldtype === "Date") {
				compareFn = (cell, keyword) => {
					if (!cell.content) return null;
					if (keyword.length !== "YYYY-MM-DD".length) return null;

					const keywordValue = frappe.datetime.user_to_obj(keyword);
					const cellValue = frappe.datetime.str_to_obj(cell.content);
					return [+cellValue, +keywordValue];
				};
			}

			return Object.assign(column, {
				id: column.fieldname,
				// The label of a script report may come untranslated from the backend: it is translated here
				// (a label translated already has no message of its own and stays as it is).
				// beeone: the header of resources «one under another» shows the labels of the parts one under another
				name: column.bo_stack
					? `<span class="bo-stack bo-stack-head">${column.bo_stack
							.map((p) => `<span class="bo-stack-line">${frappe.utils.escape_html(__(p.label || ""))}</span>`)
							.join("")}</span>`
					: __(column.label),
				width: parseInt(column.width) || null,
				editable: column.editable ?? false,
				compareValue: compareFn,
				format: (value, row, column, data, filter) => {
					if (this.report_settings.formatter) {
						return this.report_settings.formatter(
							value,
							row,
							column,
							data,
							format_cell,
							filter
						);
					}
					return format_cell(value, row, column, data);
				},
			});
		});
	}

	prepare_data(data) {
		return data.map((row) => {
			let row_obj = {};
			if (Array.isArray(row)) {
				this.columns.forEach((column, i) => {
					row_obj[column.id] = row[i];
				});

				return row_obj;
			}
			return row;
		});
	}

	get_visible_columns() {
		const visible_column_ids = this.datatable.datamanager
			.getColumns(true)
			.map((col) => col.id);

		return visible_column_ids
			.map((id) => this.columns.find((col) => col.id === id))
			.filter(Boolean);
	}

	get_filter_values(raise) {
		// check for mandatory property for filters added via UI
		if (raise) {
			const mandatory = this.filters.filter((f) => f.df.reqd || f.df.mandatory);
			const missing_mandatory = mandatory.filter((f) => !f.get_value());
			if (missing_mandatory.length > 0) {
				let message = __("Please set filters");
				this.hide_loading_screen();
				this.toggle_message(raise, message);
				throw "Filter missing";
			}
		}

		raise && this.toggle_message(false);

		return this.filters
			.filter((f) => {
                const value = f.get_value?.();
                // Unchecked checks and numeric zero are explicit selections.
                return f.df.fieldtype === "Check" || value === 0 || !!value;
            })
			.map((f) => {
				var v = f.get_value();
				// hidden fields dont have $input
				if (f.df.hidden) v = f.value;
				if (v === "%") v = null;
				if (f.df.wildcard_filter) {
					v = `%${v}%`;
				}
				return {
					[f.df.fieldname]: v,
				};
			})
			.reduce((acc, f) => {
				Object.assign(acc, f);
				return acc;
			}, {});
	}

	get_filter(fieldname, warn = true) {
		const field = (this.filters || []).find((f) => f.df.fieldname === fieldname);
		if (!field && warn) {
			console.warn(`[Query Report] Invalid filter: ${fieldname}`);
		}
		return field;
	}

	get_filter_value(fieldname, warn = true) {
		const field = this.get_filter(fieldname, warn);
		return field ? field.get_value() : null;
	}

	async set_filter_value(fieldname, value) {
		let field_value_map = {};
		if (typeof fieldname === "string") {
			field_value_map[fieldname] = value;
		} else {
			field_value_map = fieldname;
		}

		const previously_suppressed = this._no_refresh;
		const epoch = this._no_refresh_epoch;
		this._no_refresh = true;
		try {
			for (const fieldname of Object.keys(field_value_map)) {
				const value = field_value_map[fieldname];
				const filter = this.get_filter(fieldname);
				if (filter) {
					await filter.set_value(value);
				}
			}
		} finally {
			// beeone: the report has lifted the suppression meanwhile (the end of refresh_report): it stays lifted
			this._no_refresh = epoch === this._no_refresh_epoch ? previously_suppressed : false;
		}
		if (!previously_suppressed) this.refresh(true);
	}

	make_access_log(method, file_format) {
		frappe.call("frappe.core.doctype.access_log.access_log.make_access_log", {
			doctype: this.doctype || "",
			report_name: this.report_name,
			filters: this.get_filter_values(),
			file_type: file_format,
			method: method,
		});
	}

	get_validated_visible_indexes() {
		// excludes total row idx, because it will always be visible
		const visible_idx = this.datatable?.bodyRenderer.visibleRowIndices || [];

		if (!visible_idx?.length) {
			frappe.throw({
				title: __("No data to perform this action"),
				message: __("Please adjust filters to include some data"),
			});
		}

		return visible_idx;
	}

	async print_report(print_settings) {
		const filters_html = this.get_filters_html_for_print();
		const landscape = print_settings.orientation == "Landscape";

		const custom_format = await this.get_custom_format(print_settings);

		await this.render_report_letterhead(print_settings);

		this.make_access_log("Print", "PDF");

		frappe.render_grid({
			template: this.get_print_template(print_settings, custom_format),
			title: __(this.report_name),
			subtitle: print_settings?.include_filters ? filters_html : null,
			print_settings: print_settings,
			landscape: landscape,
			filters: this.get_filter_values(),
			data: this.get_data_for_print(),
			columns: this.get_columns_for_print(print_settings, custom_format),
			original_data: this.data,
			report: this,
			can_use_smaller_font: this.report_doc.is_standard === "Yes" && custom_format ? 0 : 1,
		});
	}

	async pdf_report(print_settings) {
		const base_url = frappe.urllib.get_base_url();
		const print_css = frappe.boot.print_css;
		const landscape = print_settings.orientation == "Landscape";

		const custom_format = await this.get_custom_format(print_settings);

		await this.render_report_letterhead(print_settings);

		const columns = this.get_columns_for_print(print_settings, custom_format);
		const data = this.get_data_for_print();
		const applied_filters = this.get_filter_values();
		const filters_html = this.get_filters_html_for_print();
		const template = this.get_print_template(print_settings, custom_format);
		const content = frappe.render_template(template, {
			title: __(this.report_name),
			subtitle: print_settings?.include_filters ? filters_html : null,
			filters: applied_filters,
			data: data,
			original_data: this.data,
			columns: columns,
			report: this,
			print_settings: print_settings,
		});

		// Render Report in HTML
		const html = frappe.render_template("print_template", {
			title: __(this.report_name),
			content: content,
			base_url: base_url,
			print_css: print_css,
			print_settings: print_settings,
			landscape: landscape,
			columns: columns,
			lang: frappe.boot.lang,
			layout_direction: frappe.utils.is_rtl() ? "rtl" : "ltr",
			can_use_smaller_font: this.report_doc.is_standard === "Yes" && custom_format ? 0 : 1,
		});

		let filter_values = [],
			name_len = 0;
		for (var key of Object.keys(applied_filters)) {
			name_len = name_len + applied_filters[key].toString().length;
			if (name_len > 200) break;
			filter_values.push(applied_filters[key]);
		}

		if (filter_values.length) {
			print_settings.report_name = `${__(this.report_name)}_${filter_values.join("_")}.pdf`;
		} else {
			print_settings.report_name = `${__(this.report_name)}.pdf`;
		}
		frappe.render_pdf(html, print_settings);
	}

	async get_custom_format(print_settings) {
		let custom_format = this.report_settings.html_format || null;

		const print_format = print_settings.print_format || print_settings.report;

		if (print_format) {
			custom_format = await this.get_report_print_format(print_format);
		} else if (
			!print_settings.columns?.length &&
			typeof this.report_settings.get_pdf_format === "function"
		) {
			custom_format = await this.report_settings.get_pdf_format(this, custom_format);
		}

		return custom_format;
	}

	get_print_template(print_settings, custom_format) {
		return print_settings.columns?.length || !custom_format ? "print_grid" : custom_format;
	}

	async get_report_print_format(print_format) {
		const r = await frappe.call({
			method: "frappe.desk.query_report.get_print_format_data",
			args: { print_format },
		});
		if (r && r.message && r.message.html) {
			const css = r.message.css || "";
			const html = r.message.html || "";
			return `<style>${css}</style>${html}`;
		} else {
			frappe.msgprint(__("Print Format not found"));
			return null;
		}
	}

	async render_report_letterhead(print_settings) {
		if (!print_settings.with_letter_head || !print_settings.letter_head_name) return;

		const filters = this.get_filter_values ? this.get_filter_values() : {};
		const doc_context = Object.assign({}, filters);

		if (!doc_context.company) {
			doc_context.company = frappe.defaults.get_default("company");
		}

		try {
			const r = await frappe.call("frappe.utils.print_format.render_letterhead_for_print", {
				letterhead: print_settings.letter_head_name,
				doc: doc_context,
			});
			if (r.message) {
				print_settings.letter_head = r.message;
			}
		} catch (e) {
			// fall back silently if rendering fails
			console.warn("[Query Report] Letterhead render failed", e);
		}
	}

	get_filters_html_for_print() {
		const applied_filters = this.get_filter_values();

		return Object.keys(applied_filters)
			.map((fieldname) => {
				const docfield = frappe.query_report.get_filter(fieldname).df;
				const value = applied_filters[fieldname];

				if (frappe.utils.is_empty(value) || docfield.hidden_due_to_dependency) {
					return null;
				}

				let display_value = value;

				if (docfield.fieldtype === "Check") {
					display_value = this.boolean_labels[cint(value)];
				} else {
					display_value = frappe.format(value, docfield, { for_print: true });
				}

				return `<div class="filter-row">
					<strong>${__(docfield.label, null, docfield.parent)}:</strong> ${display_value}
				</div>`;
			})
			.join("");
	}

	export_report() {
		const extra_fields = [];
		const applied_filters = this.get_applied_filters(this.get_filter_values());

		if (this.tree_report) {
			extra_fields.push({
				label: __("Include indentation"),
				fieldname: "include_indentation",
				fieldtype: "Check",
			});
		}

		if (applied_filters && Object.keys(applied_filters).length > 0) {
			extra_fields.push({
				label: __("Include filters"),
				fieldname: "include_filters",
				fieldtype: "Check",
			});
		}

		if (this.report_settings.export_hidden_cols) {
			const hidden_fields = new Set();

			this.columns.forEach((column) => {
				if (column.hidden) {
					hidden_fields.add(column.label);
				}
			});

			if (hidden_fields.size) {
				extra_fields.push(
					{
						fieldname: "column_break_1",
						fieldtype: "Column Break",
					},
					{
						label: __("Include hidden columns"),
						fieldname: "include_hidden_columns",
						fieldtype: "Check",
						description: __("Hidden columns include: <br> {0}", [
							frappe.utils.comma_and(Array.from(hidden_fields)),
						]),
					}
				);
			}
		}
		this.export_dialog = frappe.report_utils.get_export_dialog(
			__(this.report_name),
			extra_fields,
			({
				file_format,
				include_indentation,
				include_filters,
				export_in_background,
				include_hidden_columns,
				csv_delimiter,
				csv_quoting,
				csv_decimal_sep,
			}) => {
				this.make_access_log("Export", file_format);

				const has_datatable = !!this.datatable;
				let visible_idx = has_datatable ? this.get_validated_visible_indexes() : [];

				const filters = this.get_filter_values(true);
				const applied_filters = this.get_applied_filters(filters);

				if (this.prepared_report_name) {
					filters.prepared_report_name = this.prepared_report_name;
				}

				// visible_idx is a list of ORIGINAL row indices in DISPLAY order
				// having both search-filter narrowing AND column sort. Only skip sending it
				// when it exactly matches the default identity order [0, 1, ..., N-1]
				// (i.e. neither sorted nor filtered), otherwise the server-side
				// export would silently drop the user's UI sort direction.
				const totalRows = this.data.length - (this.raw_data.add_total_row ? 1 : 0);
				const isIdentityOrder =
					visible_idx.length === totalRows && visible_idx.every((idx, i) => idx === i);
				const ignore_visible_idx = !has_datatable || isIdentityOrder;
				visible_idx = ignore_visible_idx ? [] : visible_idx;

				const args = {
					cmd: "frappe.desk.query_report.export_query",
					report_name: this.report_name,
					custom_columns: this.custom_columns?.length ? this.custom_columns : [],
					file_format_type: file_format,
					filters: filters,
					applied_filters: applied_filters,
					visible_idx,
					ignore_visible_idx,
					csv_delimiter,
					csv_quoting,
					csv_decimal_sep,
					include_indentation,
					include_filters,
					export_in_background,
					include_hidden_columns,
				};
				if (export_in_background) {
					frappe.call({
						method: args.cmd,
						args,
					});
				} else {
					open_url_post(frappe.request.url, args);
				}
				this.export_dialog.hide();
			}
		);

		this.export_dialog.show();
	}

	get_applied_filters(filters) {
		// Return filters which are not hidden_due_to_dependency
		// Filters with Label as key and Value as value
		const applied_filters = {};

		for (const [key, value] of Object.entries(filters)) {
			const df = frappe.query_report.get_filter(key).df;
			if (!df.hidden_due_to_dependency) {
				applied_filters[df.label] =
					df.fieldtype === "Check" ? this.boolean_labels[cint(value)] : value;
			}
		}

		return applied_filters;
	}

	get_data_for_csv(include_indentation) {
		const rows = this.datatable.bodyRenderer.visibleRows;
		if (this.raw_data.add_total_row) {
			rows.push(this.datatable.bodyRenderer.getTotalRow());
		}
		return rows.map((row) => {
			const standard_column_count = this.datatable.datamanager.getStandardColumnCount();
			return row.slice(standard_column_count).map((cell, i) => {
				if (cell.column.fieldtype === "Duration") {
					cell.content = frappe.utils.get_formatted_duration(cell.content);
				}
				if (include_indentation && i === 0) {
					cell.content = "   ".repeat(row.meta.indent) + (cell.content ?? "");
				}
				return cell.content ?? "";
			});
		});
	}

	get_data_for_print() {
		if (!this.data.length) {
			return [];
		}

		const rows = this.datatable.datamanager.rowViewOrder
			.map((index) => {
				if (this.datatable.bodyRenderer.visibleRowIndices.includes(index)) {
					return this.data[index];
				}
			})
			.filter(Boolean);

		if (this.raw_data.add_total_row && !this.report_settings.tree) {
			let totalRow = this.datatable.bodyRenderer.getTotalRow().reduce((row, cell) => {
				row[cell.column.id] = cell.content;
				row.is_total_row = true;
				return row;
			}, {});
			if (!totalRow?.currency && rows[0]?.currency) {
				totalRow.currency = rows[0].currency;
			}
			rows.push(totalRow);
		}
		return rows;
	}

	get_columns_for_print(print_settings, custom_format) {
		let columns = [];

		if (print_settings && print_settings.columns?.length) {
			columns = this.get_visible_columns().filter((column) =>
				print_settings.columns.includes(column.fieldname)
			);
		} else {
			columns = custom_format ? this.columns : this.get_visible_columns();
		}

		return columns;
	}

	get_menu_items() {
		let items = [
			{
				label: __("Refresh"),
				action: () => this.refresh(),
				class: "visible-xs",
			},
			{
				label: __("Edit"),
				action: () => frappe.set_route("Form", "Report", this.report_name),
				condition: () => frappe.user.is_report_manager(),
				standard: true,
			},
			{
				label: __("Documentation"),
				action: () => window.open(this.report_doc.documentation_url),
				condition: () => !!this.report_doc?.documentation_url,
				standard: true,
			},
			{
				label: __("Print"),

				action: () => {
					this.get_validated_visible_indexes();

					let dialog = frappe.ui.get_print_settings(
						false,
						(print_settings) => this.print_report(print_settings),
						this.report_doc.letter_head,
						this.get_visible_columns(),
						true
					);
					this.add_portrait_warning(dialog);
				},
				condition: () => frappe.model.can_print(this.report_doc.ref_doctype),
				standard: true,
			},
			{
				label: __("PDF"),
				action: () => {
					this.get_validated_visible_indexes();

					let dialog = frappe.ui.get_print_settings(
						false,
						(print_settings) => this.pdf_report(print_settings),
						this.report_doc.letter_head,
						this.get_visible_columns(),
						true,
						"PDF Settings",
						this.report_doc.default_print_format
					);
					this.add_portrait_warning(dialog);
				},
				condition: () => frappe.model.can_print(this.report_doc.ref_doctype),
				standard: true,
			},
			{
				label: __("Export"),
				action: () => this.export_report(),
				condition: () => frappe.model.can_export(this.report_doc.ref_doctype),
				standard: true,
			},
			{
				label: __("Setup Auto Email"),
				action: () =>
					frappe.set_route("List", "Auto Email Report", { report: this.report_name }),
				standard: true,
			},
			{
				label: __("User Permissions"),
				action: () =>
					frappe.set_route("List", "User Permission", {
						doctype: "Report",
						name: this.report_name,
					}),
				condition: () => frappe.user.has_role("System Manager"),
				standard: true,
			},
		];

		if (frappe.user.is_report_manager()) {
			items.push({
				label: __("Save"),
				action: () => {
					let d = new frappe.ui.Dialog({
						title: __("Save Report"),
						fields: [
							{
								fieldtype: "Data",
								fieldname: "report_name",
								label: __("Report Name"),
								default:
									this.report_doc.is_standard == "No" ? this.report_name : "",
								reqd: true,
							},
						],
						primary_action: (values) => {
							frappe.call({
								method: "frappe.desk.query_report.save_report",
								args: {
									reference_report: this.report_name,
									report_name: values.report_name,
									columns: this.get_visible_columns(),
									filters: this.get_filter_values(),
								},
								callback: function (r) {
									this.show_save = false;
									d.hide();
									frappe.set_route("query-report", r.message);
								},
							});
						},
					});
					d.show();
				},
				standard: true,
			});
		}

		return items;
	}

	// beeone: the tab «Колонки» of the report settings (Actions → Settings), once the menu item "Add Column": a field
	// of a document the report links to, as a new column. `get_dialog()` gives the dialog the fields are in.
	add_column_fields(get_dialog) {
		return [
			{
				fieldtype: "Select",
				fieldname: "column_doctype",
				label: __("From Document Type"),
				options: this.linked_doctypes?.map((df) => ({
					// beeone: translated names, the label of the report column of the link
					label: (() => {
						const column = (this.columns || []).find((c) => c.fieldname === df.fieldname);
						const label = (column && column.label) || df.label;
						return label && __(label) !== __(df.doctype)
							? __(df.doctype) + " (" + __(label) + ")"
							: __(df.doctype);
					})(),
					value: JSON.stringify({ doctype: df.doctype, fieldname: df.fieldname }),
				})),
				change: () => {
					const d = get_dialog();
					const value = d.get_value("column_doctype");
					if (!value) return;
					const { doctype } = JSON.parse(value);
					frappe.model.with_doctype(doctype, () => {
						const options = frappe.meta
							.get_docfields(doctype)
							.filter(frappe.model.is_value_type)
							.map((df) => ({ label: __(df.label), value: df.fieldname }))
							.sort((a, b) => (a.label || "").localeCompare(b.label || ""));
						d.set_df_property("column_field", "options", options);
						d.get_field("column_field")?.set_data(options);
						d.set_value("column_field", "");
					});
				},
			},
			{
				fieldtype: "Autocomplete",
				label: __("Field"),
				fieldname: "column_field",
				options: [],
			},
			{
				fieldtype: "Autocomplete",
				label: __("Insert After"),
				fieldname: "column_insert_after",
				options: (this.columns || []).map((col) => ({
					label: col.name || col.label,
					value: col.fieldname,
				})),
			},
		];
	}

	// the column chosen on the tab «Колонки»; a promise, resolved when the column is in the table
	add_column(values) {
		if (!values.column_doctype || !values.column_field) {
			frappe.msgprint(__("Choose the document type and the field of the new column"));
			return Promise.reject();
		}
		const { doctype, fieldname } = JSON.parse(values.column_doctype);
		const field = values.column_field;
		const df = frappe.meta.get_docfield(doctype, field);
		// no place chosen: after the first column (the group or the name of a row)
		const insert_after_index = values.column_insert_after
			? this.columns.findIndex((column) => column.fieldname === values.column_insert_after)
			: 0;
		const names = this.doctype_field_map[doctype][fieldname].names;
		const custom_columns = [
			{
				fieldname: this.columns.map((column) => column.fieldname).includes(df.fieldname)
					? df.fieldname + "-" + frappe.scrub(doctype)
					: df.fieldname,
				fieldtype: df.fieldtype,
				label: df.label,
				insert_after_index: insert_after_index,
				link_field: { fieldname, names },
				doctype,
				options: df.options,
				width: 100,
			},
		];
		this.custom_columns = this.custom_columns.concat(custom_columns);
		return frappe
			.xcall("frappe.desk.query_report.get_data_for_custom_field", {
				field,
				doctype,
				names: Array.from(names),
			})
			.then((custom_data) =>
				this.add_custom_column(
					custom_columns,
					custom_data,
					{ doctype, fieldname, field },
					insert_after_index
				)
			);
	}

	add_portrait_warning(dialog) {
		if (this.columns.length > 10) {
			dialog.set_df_property("orientation", "change", () => {
				let value = dialog.get_value("orientation");
				let description =
					value === "Portrait"
						? __("Report with more than 10 columns looks better in Landscape mode.")
						: "";
				dialog.set_df_property("orientation", "description", description);
			});
		}
	}

	add_custom_column(custom_column, custom_data, new_column_data, insert_after_index) {
		const column = this.prepare_columns(custom_column);
		const column_field = new_column_data.field;

		this.columns.splice(insert_after_index + 1, 0, column[0]);

		this.data.forEach((row) => {
			if (column[0].fieldname.includes("-")) {
				row[column_field + "-" + frappe.scrub(new_column_data.doctype)] =
					custom_data[row[new_column_data.fieldname]];
			} else {
				row[column_field] = custom_data[row[new_column_data.fieldname]];
			}
		});

		this.render_datatable();
	}

	get_linked_doctypes() {
		let doctypes = [];
		let dynamic_links = [];
		let dynamic_doctypes = new Set();
		this.doctype_field_map = {};

		this.columns.forEach((df) => {
			if (df.fieldtype == "Link" && df.options && df.options != "Currency") {
				doctypes.push({
					doctype: df.options,
					fieldname: df.fieldname,
				});
			} else if (df.fieldtype == "Dynamic Link" && df.options) {
				dynamic_links.push({
					link_name: df.options,
					fieldname: df.fieldname,
				});
			}
		});

		// beeone: the links a report keeps in its rows without a Link column (the group reports of BeeOne:
		// `item`, `drill_item`, `drill_warehouse` ...): a key that names a DocType the user can read, with the
		// `drill_` prefix dropped, is a link too ("drill_item" → Item); its values are the names of the records
		const readable = new Set(frappe.boot.user.can_read || []);
		const seen = new Set(doctypes.map((d) => d.fieldname).concat(this.columns.map((c) => c.fieldname)));
		const row_keys = new Set();
		(this.data || []).forEach((row) => {
			// a drill-down kept as {filters: {item: ...}} (Sales Report): its values as drill_<key> of the row
			const nested = row && row.drill && row.drill.filters;
			if (nested && typeof nested === "object") {
				Object.entries(nested).forEach(([key, value]) => {
					if (typeof value === "string" && row["drill_" + key] === undefined) row["drill_" + key] = value;
				});
			}
		});
		(this.data || []).slice(0, 500).forEach((row) => {
			Object.keys(row || {}).forEach((key) => {
				if (typeof row[key] === "string" && row[key]) row_keys.add(key);
			});
		});
		// the DocType of a key: the filter of the report with that fieldname (warehouse → Business Unit), else the
		// DocType the key names
		const by_filter = {};
		(this.filters || []).forEach((f) => {
			const df = f.df || {};
			if (["Link", "MultiSelectList", "Table MultiSelect"].includes(df.fieldtype) && df.options)
				by_filter[df.fieldname] = { doctype: df.options, label: df.label };
		});
		row_keys.forEach((key) => {
			const name = key.replace(/^drill_/, "");
			const doctype = (by_filter[name] || {}).doctype || frappe.unscrub(name);
			if (seen.has(key) || !readable.has(doctype) || frappe.model.is_single(doctype)) return;
			if (doctypes.some((d) => d.doctype === doctype)) return;
			doctypes.push({ doctype, fieldname: key, label: (by_filter[name] || {}).label });
		});

		this.data.forEach((row) => {
			dynamic_links.forEach((field) => {
				if (row[field.link_name]) {
					dynamic_doctypes.add(row[field.link_name] + ":" + field.fieldname);
				}
			});
		});

		doctypes = doctypes.concat(
			Array.from(dynamic_doctypes).map((d) => {
				const doc_field_pair = d.split(":");
				return {
					doctype: doc_field_pair[0],
					fieldname: doc_field_pair[1],
				};
			})
		);

		doctypes.forEach((doc) => {
			if (!this.doctype_field_map[doc.doctype]) {
				this.doctype_field_map[doc.doctype] = {};
			}
			this.doctype_field_map[doc.doctype][doc.fieldname] = {};
			this.doctype_field_map[doc.doctype][doc.fieldname] = { names: new Set() };
		});
		this.data.forEach((row) => {
			doctypes.forEach((doc) => {
				if (row[doc.fieldname] != null) {
					this.doctype_field_map[doc.doctype][doc.fieldname].names.add(
						row[doc.fieldname]
					);
				}
			});
		});

		return doctypes;
	}

	setup_report_wrapper() {
		if (this.$report) return;

		// Remove border from
		$(".page-head-content").removeClass("border-bottom");

		let page_form = this.page.main.find(".page-form");
		this.$status = $(`<div class="form-message text-muted small bo-report-status"></div>`)
			.hide()
			.insertAfter(page_form);
		this.$report_message = $(`<div class="form-message text-muted small"></div>`)
			.hide()
			.insertAfter(this.$status);
		this.$summary = $(`<div class="report-summary"></div>`).hide().appendTo(this.page.main);

		this.$chart = $('<div class="chart-wrapper">').hide().appendTo(this.page.main);

		this.$loading = $(this.message_div("")).hide().appendTo(this.page.main);
		this.$report = $('<div class="report-wrapper">').appendTo(this.page.main);
		this.$message = $(this.message_div("")).hide().appendTo(this.page.main);
	}

	show_status(status_message) {
		this.$status.html(status_message).show();
	}
	show_report_message(message) {
		if (this.report_settings.hide_screen_header && Array.isArray(message)) {
			this.$report_message.empty().hide();
			return;
		}
		// beeone: a list of lines (the header of a report: title, organizations, date) is one line each, not glued
		if (Array.isArray(message)) {
			message = message.map((line) => `<div class="bo-report-line">${line}</div>`).join("");
		}
		this.$report_message.html(message).show();
	}
	hide_status() {
		this.$status.hide();
	}

	show_footer_message() {
		// beeone: no footer, as in 1C. The levels of a tree report are buttons in the page head; the hint about the
		// filter row (it is off) and the execution time are not shown.
		this.$report_footer && this.$report_footer.remove();
		this.$report_footer = $(`<div class="report-footer bo-report-footer"></div>`).appendTo(this.page.main);
		this.page.wrapper.find(".bo-tree-bar").remove();
		this.$tree_footer = null;
		if (!this.tree_report) return;
		const depth = this.bo_tree_depth || 1;
		const levels = Array.from(
			{ length: depth },
			(_, i) =>
				`<button class="btn btn-xs btn-default" data-bo-level="${i}" title="${__("Level")} ${i + 1}">${i + 1}</button>`
		).join("");
		this.$tree_footer = $(`<div class="bo-tree-bar">
			<input id="tree-level" type="hidden" value="${depth}">
			${levels}
			<button class="btn btn-xs btn-default" data-action="expand_all_rows" title="${__("Expand All")}">${__("Expand All")}</button>
			<button class="btn btn-xs btn-default" data-action="collapse_all_rows" title="${__("Collapse All")}">${__("Collapse All")}</button>
		</div>`).prependTo(this.page.wrapper.find(".page-head .row").first());
		const all_open = this.report_settings.initial_depth !== 0;
		this.$tree_footer.find("[data-action=expand_all_rows]").toggle(!all_open);
		this.$tree_footer.find("[data-action=collapse_all_rows]").toggle(all_open);
		this.$tree_footer.on("click", "[data-bo-level]", (e) => {
			this.$tree_footer.find("#tree-level").val(cint(e.currentTarget.dataset.boLevel) + 1);
			this.set_tree_level();
		});
	}

	expand_all_rows() {
		this.$tree_footer.find("[data-action=expand_all_rows]").hide();
		let rows = this.datatable.rowmanager.datamanager.getRows();
		let maxDepth = rows.reduce((max, row) => {
			return Math.max(max, row.meta.indent || 0);
		}, 0);
		var treeLevel = maxDepth + 1;
		this.$tree_footer.find("#tree-level").val(treeLevel);
		this.datatable.rowmanager.expandAllNodes();
		this.$tree_footer.find("[data-action=collapse_all_rows]").show();
	}

	collapse_all_rows() {
		this.$tree_footer.find("[data-action=collapse_all_rows]").hide();
		this.$tree_footer.find("#tree-level").val(1);
		this.datatable.rowmanager.collapseAllNodes();
		this.$tree_footer.find("[data-action=expand_all_rows]").show();
	}

	set_tree_level() {
		var inputVal = parseInt(this.$tree_footer.find("#tree-level").val(), 10) || 0;
		let rows = this.datatable.rowmanager.datamanager.getRows();
		let maxDepth = rows.reduce((max, row) => {
			return Math.max(max, row.meta.indent || 0);
		}, 0);
		var treeLevel = Math.min(maxDepth + 1, Math.max(1, inputVal));
		var treeDepth = treeLevel - 1;
		this.$tree_footer.find("#tree-level").val(treeLevel);
		if (treeDepth === 0) {
			this.$tree_footer.find("[data-action=collapse_all_rows]").hide();
		} else {
			this.$tree_footer.find("[data-action=collapse_all_rows]").show();
		}
		this.datatable.rowmanager.setTreeDepth(treeDepth);
		if (treeDepth === 0) {
			this.$tree_footer.find("[data-action=expand_all_rows]").show();
		} else {
			this.$tree_footer.find("[data-action=expand_all_rows]").hide();
		}
	}

	message_div(message) {
		return `<div class='flex justify-center align-center text-muted' style='height: calc(100vh - 280px);'>
			<div>${message}</div>
		</div>`;
	}

	toggle_nothing_to_show(flag) {
		let message =
			this.prepared_report && !this.prepared_report_document
				? __(
						"This is a background report. Please set the appropriate filters and then generate a new one."
				  )
				: this.get_no_result_message();

		this.toggle_message(flag, message);

		if (flag && this.prepared_report) {
			if (!this.primary_button.is(":visible")) {
				this.add_prepared_report_buttons();
			}
		}
	}

	toggle_message(flag, message) {
		if (flag) {
			this.$message.find("div").html(message);
			this.$message.show();
		} else {
			this.$message.hide();
		}
	}

	toggle_filter_display(fieldname, flag) {
		this.$page.find(`div[data-fieldname=${fieldname}]`).toggleClass("hide-control", flag);
	}

	toggle_report(flag) {
		this.$report.toggle(flag);
		this.$chart.toggle(flag);
		this.$summary.toggle(flag);
		this.$report_message.toggle(flag);
	}

	toggle_print_buttons(show) {
		const menu = this.page.menu;
		menu.find('[data-label="Print"]').parent().parent().toggle(show);
		menu.find('[data-label="PDF"]').parent().parent().toggle(show);
	}

	get_checked_items(only_docnames) {
		const indexes = this.datatable.rowmanager.getCheckedRows();

		return indexes.reduce((items, i) => {
			if (i === undefined) return items;

			const item = this.data[i];
			items.push(only_docnames ? item.name : item);
			return items;
		}, []);
	}

	// backward compatibility
	get get_values() {
		return this.get_filter_values;
	}

	add_translate_data_checkbox() {
		if (this.report_doc.add_translate_data) {
			let filter_config = {
				fieldname: "translate_data",
				fieldtype: "Check",
				label: __("Translate Data"),
			};
			this.report_settings.filters.push(filter_config);
		}
	}
};
