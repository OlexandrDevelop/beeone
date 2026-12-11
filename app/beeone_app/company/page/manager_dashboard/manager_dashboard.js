// Copyright (c) 2026, BeeOne contributors
// License: MIT. See LICENSE

// Manager Dashboard: parameters, report variants, blocks of widget cards, page settings, export and A4 print.
const MD = "beeone_app.company.page.manager_dashboard.manager_dashboard.";

frappe.pages["manager-dashboard"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Монітор керівника"),
		single_column: true,
	});
	const body = $('<div class="manager-dashboard"></div>').appendTo($(page.body));
	const state = { params: { period: "month", compare_previous: 1 }, variant: "main", layout: null, meta: null };

	// «# ##0,00» for sums, «# ##0» for counts (docs/компанія/монітор-керівника.md, «Колонки»)
	const COUNT_WIDGETS = ["orders"];

	function format_value(v, count) {
		if (v === null || v === undefined) return "";
		const digits = count ? 0 : 2;
		return Number(v).toLocaleString("uk-UA", { minimumFractionDigits: digits, maximumFractionDigits: digits });
	}

	// bars of the revenue by the sections of the period; the tooltip is the label and the sum
	function render_chart(rows) {
		const chart = $("<div class='widget-chart'>");
		const max = Math.max(...rows.map((r) => Number(r.revenue) || 0), 0);
		rows.forEach((r) => {
			const revenue = Number(r.revenue) || 0;
			$("<div class='widget-bar'>")
				.css("height", `${max > 0 ? Math.max((revenue / max) * 100, 2) : 2}%`)
				.attr("title", `${r.label}: ${format_value(revenue)}`)
				.appendTo(chart);
		});
		return chart;
	}

	// «Докладніше»: the report or list with the filters set; no link when the user may not open it
	function open_drilldown(link) {
		frappe.route_options = Object.assign({}, link.filters);
		if (link.report) {
			frappe.set_route("query-report", link.report);
		} else {
			frappe.set_route("List", link.doctype);
		}
	}

	function render_card(w, links) {
		const card = $("<div class='manager-dashboard-widget'>").attr("data-widget", w.id);
		$("<div class='widget-title'>").text(__(w.title)).appendTo(card);
		if (w.empty) {
			$("<div class='widget-caption'>").text(w.empty).appendTo(card);
		} else {
			$("<div class='widget-value'>")
				.attr("data-tone", (w.tones || {}).value || "")
				.text(format_value(w.value, COUNT_WIDGETS.includes(w.id)))
				.appendTo(card);
			if (w.overdue) {
				$("<div class='widget-overdue'>")
					.attr("data-tone", (w.tones || {}).overdue || "")
					.text(`${__("з них прострочено")}: ${format_value(w.overdue)}`)
					.appendTo(card);
			}
			if (w.change_percent) {
				$("<div class='widget-change'>").text(w.change_percent).appendTo(card);
			}
			$("<div class='widget-caption'>").text(w.caption || "").appendTo(card);
		}
		const link = links[w.id];
		if (w.drilldown && link) {
			$("<a class='widget-more' href='#'>")
				.text(__("Докладніше"))
				.attr("data-drilldown", w.drilldown)
				.on("click", (e) => {
					e.preventDefault();
					open_drilldown(link);
				})
				.appendTo(card);
		}
		return card;
	}

	// every start of refresh() takes a number; a slow answer of an earlier start is dropped (the parameters fire
	// several refreshes in a row, each answer used to draw the blocks again)
	let refresh_no = 0;

	function refresh(force) {
		const mine = ++refresh_no;
		Promise.all([
			frappe.call(MD + "get_page", { params: state.params, variant: state.variant, refresh: force ? 1 : 0 }),
			frappe.call("beeone_app.company.dashboard.drilldown.get_drilldowns", { params: state.params }),
		])
			.then(([r, d]) => {
				if (mine !== refresh_no) return;
				body.empty();
				const links = d.message || {};
				const blocks = (r.message && r.message.blocks) || [];
				blocks.forEach((b) => {
					const section = $("<div class='manager-dashboard-block'>").attr("data-block", b.id).appendTo(body);
					$("<h4>").text(__(b.title)).appendTo(section);
					const row = $("<div class='manager-dashboard-cards'>").appendTo(section);
					b.widgets.forEach((w) => render_card(w, links).appendTo(row));
				});
			});
	}

	function export_file(format) {
		const args = $.param({
			cmd: "beeone_app.company.dashboard.export.export_dashboard",
			params: JSON.stringify(state.params),
			format: format,
			variant: state.variant,
		});
		window.open(`/api/method/beeone_app.company.dashboard.export.export_dashboard?${args}`);
	}

	function page_settings() {
		const blocks = state.layout.blocks;
		const fields = [{ fieldtype: "HTML", fieldname: "hint", options: `<p class='text-muted'>${__("Порядок блоків — зверху вниз; приховані блоки не показуються")}</p>` }];
		blocks.forEach((b, i) => {
			fields.push({ fieldtype: "Int", fieldname: `order_${b.id}`, label: __(state.meta.block_titles[b.id]) + " — " + __("порядок"), default: i + 1 });
			fields.push({ fieldtype: "Check", fieldname: `hide_${b.id}`, label: __("Приховати"), default: b.hidden });
		});
		if (state.meta.can_set_cache) {
			fields.push({ fieldtype: "Int", fieldname: "cache_minutes", label: __("Кеш показників, хв (0 — вимкнено)"), default: state.meta.cache_minutes });
		}
		const dialog = new frappe.ui.Dialog({
			title: __("Налаштування сторінки"),
			fields: fields,
			primary_action_label: __("Зберегти"),
			primary_action: (v) => {
				const ordered = blocks
					.map((b) => ({ id: b.id, hidden: v[`hide_${b.id}`] ? 1 : 0, order: v[`order_${b.id}`] }))
					.sort((a, b) => a.order - b.order);
				const saves = [frappe.call(MD + "save_layout", { layout_data: { blocks: ordered } })];
				if (state.meta.can_set_cache && v.cache_minutes !== state.meta.cache_minutes) {
					saves.push(frappe.call(MD + "set_cache_minutes", { minutes: v.cache_minutes }));
					state.meta.cache_minutes = v.cache_minutes;
				}
				Promise.all(saves).then((res) => {
					state.layout = res[0].message;
					dialog.hide();
					refresh();
				});
			},
		});
		dialog.show();
	}

	function save_variant() {
		const dialog = new frappe.ui.Dialog({
			title: __("Зберегти варіант"),
			fields: [{ fieldtype: "Data", fieldname: "title", label: __("Назва"), reqd: 1 }].concat(
				state.meta.widgets.map((w) => ({ fieldtype: "Check", fieldname: `w_${w.id}`, label: __(w.title), default: 1 }))
			),
			primary_action_label: __("Зберегти"),
			primary_action: (v) => {
				const widgets = state.meta.widgets.filter((w) => v[`w_${w.id}`]).map((w) => w.id);
				frappe.call(MD + "save_variant", { title: v.title, widgets: widgets }).then(() => {
					dialog.hide();
					load_variants(v.title);
				});
			},
		});
		dialog.show();
	}

	function load_variants(select) {
		frappe.call(MD + "get_variants").then((r) => {
			state.meta.variants = r.message;
			variant_field.df.options = r.message.map((v) => ({ value: v.id, label: v.title }));
			variant_field.refresh();
			variant_field.set_value(select || state.variant);
		});
	}

	let variant_field;

	const call = (method) => frappe.call(method).then((r) => r.message);
	Promise.all([
		call(MD + "get_layout"),
		call("beeone_app.company.dashboard.params.get_param_state"),
	]).then(([layout, ps]) => {
		state.layout = layout.layout;
		state.meta = Object.assign({}, layout, { block_titles: Object.fromEntries(layout.blocks.map((b) => [b.id, b.title])) });
		Object.assign(state.params, ps.defaults);
		variant_field = page.add_field({
			fieldname: "variant",
			fieldtype: "Select",
			label: __("Варіант"),
			options: layout.variants.map((v) => ({ value: v.id, label: v.title })),
			default: "main",
			change: () => {
				state.variant = variant_field.get_value() || "main";
				refresh();
			},
		});
		layout.params.forEach((p) => {
			if (!ps.visibility[p.fieldname]) {
				return;
			}
			const initial = ps.defaults[p.fieldname];
			const field = page.add_field({
				fieldname: p.fieldname,
				fieldtype: p.fieldtype,
				options: p.options,
				label: __(p.label),
				default: initial,
				get_query: ps.filters[p.fieldname] ? () => ({ filters: ps.filters[p.fieldname] }) : undefined,
				change: () => {
					state.params[p.fieldname] = field.get_value();
					refresh();
				},
			});
			if (initial !== undefined && initial !== null) {
				field.set_value(initial);
			}
		});
		page.set_primary_action(__("Оновити"), () => refresh(true));
		page.add_menu_item(__("Налаштування сторінки"), page_settings);
		page.add_menu_item(__("Зберегти варіант"), save_variant);
		page.add_menu_item(__("Експорт в Excel"), () => export_file("xlsx"));
		page.add_menu_item(__("Експорт в PDF"), () => export_file("pdf"));
		page.add_menu_item(__("Друк A4"), () => export_file("print"));
		refresh();
	});
	wrapper.manager_dashboard = { state, refresh };
};
