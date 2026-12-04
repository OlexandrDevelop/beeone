// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// Page «Робоче місце менеджера»: parameters (PRD-185), list, totals and order panel (PRD-186).
// The commands over the selected order are PRD-187. The page keeps no data: everything comes from the server.
frappe.pages["sales-manager-workplace"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Робоче місце менеджера"),
		single_column: true,
	});
	const body = $('<div class="sales-manager-workplace"></div>').appendTo($(page.body));
	const totals_area = $('<div class="smw-totals"></div>').appendTo(body);
	const list_area = $('<div class="smw-list"></div>').appendTo(body);
	const panel_area = $('<div class="smw-panel"></div>').appendTo(body);
	const state = { filters: {}, selected: null };
	const method = "beeone_app.sales.page.sales_manager_workplace.sales_manager_workplace.";
	const commands = "beeone_app.sales.page.sales_manager_workplace.commands.";

	const TOTALS = [
		["open_count", "Відкритих замовлень", "Int"],
		["open_amount", "Сума відкритих", "Currency"],
		["to_ship_amount", "До відвантаження", "Currency"],
		["to_pay_amount", "До оплати", "Currency"],
		["overdue_count", "Прострочених", "Int"],
	];

	function format(value, fieldtype, currency) {
		const df = { fieldtype: fieldtype };
		if (!currency) return frappe.format(value, df);
		// get_field_currency reads the code from doc[df.options]
		df.options = "currency";
		return frappe.format(value, df, {}, { currency: currency });
	}

	// Totals are summed over the listed orders: show the currency only when they share one.
	function common_currency(orders) {
		const set = new Set((orders || []).map((o) => o.currency).filter(Boolean));
		return set.size === 1 ? [...set][0] : null;
	}

	function render_totals(totals, currency) {
		totals_area.empty();
		TOTALS.forEach(([key, label, fieldtype]) => {
			$(`<div class="smw-total" data-total="${key}" style="display:inline-block;margin-right:24px">
				<div class="text-muted">${__(label)}</div>
				<div class="h4">${format((totals || {})[key] || 0, fieldtype, fieldtype === "Currency" ? currency : null)}</div>
			</div>`).appendTo(totals_area);
		});
	}

	function render_list(orders) {
		list_area.empty();
		const table = $(`<table class="table table-bordered"><thead><tr>
			<th>${__("Номер")}</th><th>${__("Дата")}</th><th>${__("Контрагент")}</th><th>${__("Стан")}</th>
			<th>${__("Сума")}</th><th>${__("% відвантаження")}</th><th>${__("% оплати")}</th>
			<th>${__("Дата відвантаження")}</th><th>${__("Проблема")}</th><th>${__("Коментар")}</th>
		</tr></thead><tbody></tbody></table>`).appendTo(list_area);
		orders.forEach((o) => {
			const reasons = (o.problem_reasons || []).map((r) => __(r)).join(", ");
			const state_badge = o.order_state
				? `<span class="indicator-pill" style="background:${frappe.utils.escape_html(o.state_color || "#999")};color:#fff">${frappe.utils.escape_html(o.order_state_title || o.order_state)}</span>`
				: "";
			const row = $(`<tr data-name="${frappe.utils.escape_html(o.name)}" style="cursor:pointer">
				<td><a href="/app/customer-order/${encodeURIComponent(o.name)}">${frappe.utils.escape_html(o.name)}</a></td>
				<td>${frappe.datetime.str_to_user(o.posting_date)}</td>
				<td>${frappe.utils.escape_html(o.counterparty_title || o.counterparty || "")}</td>
				<td>${state_badge}</td>
				<td class="text-right">${format(o.document_amount, "Currency", o.currency)}</td>
				<td class="text-right">${o.shipped_percent == null ? "" : format(o.shipped_percent, "Percent")}</td>
				<td class="text-right">${o.paid_percent == null ? "" : format(o.paid_percent, "Percent")}</td>
				<td>${o.shipment_date ? frappe.datetime.str_to_user(o.shipment_date) : ""}</td>
				<td title="${frappe.utils.escape_html(reasons)}">${o.problem ? '<span class="text-danger">&#9888;</span>' : ""}</td>
				<td>${frappe.utils.escape_html(o.comment || "")}</td>
			</tr>`).appendTo(table.find("tbody"));
			if (o.name === state.selected) row.addClass("active");
			row.on("click", () => select_order(o.name));
		});
	}

	function render_panel(data) {
		panel_area.empty();
		const rows = (data.rows || [])
			.map(
				(r) => `<tr><td>${frappe.utils.escape_html(r.item_title || r.item || "")}</td>
					<td class="text-right">${format(r.qty, "Float")}</td>
					<td class="text-right">${format(r.reserve, "Float")}</td></tr>`
			)
			.join("");
		const related = (data.related || [])
			.map(
				(d) => `<li><a href="/app/${frappe.router.slug(d.doctype)}/${encodeURIComponent(d.name)}">${frappe.utils.escape_html(__(d.doctype))} ${frappe.utils.escape_html(d.name)}</a></li>`
			)
			.join("");
		panel_area.html(`<h5>${frappe.utils.escape_html(data.name)}</h5>
			<h6>${__("Запаси з резервом")}</h6>
			<table class="table table-bordered"><thead><tr><th>${__("Товар")}</th><th>${__("Кількість")}</th><th>${__("Резерв")}</th></tr></thead><tbody>${rows}</tbody></table>
			<h6>${__("Документи-наслідки")}</h6><ul>${related}</ul>`);
	}

	function render_commands(commands) {
		const bar = $('<div class="smw-commands" style="margin:8px 0"></div>');
		(commands || []).forEach((command) => {
			const label = (state.labels || {})[command] || command;
			$(`<button class="btn btn-default btn-sm" data-command="${command}" style="margin-right:6px">${frappe.utils.escape_html(label)}</button>`)
				.appendTo(bar)
				.on("click", () => run(command));
		});
		panel_area.prepend(bar);
	}

	function done(r) {
		const res = r.message || {};
		if (res.route) frappe.set_route(res.route);
		else if (res.doctype === "Customer Order") frappe.new_doc("Customer Order", res.defaults || {});
		else refresh();
	}

	function run(command) {
		const args = { order: state.selected, command: command };
		if (command === "change_state") {
			frappe.call(method.replace("sales_manager_workplace.", "commands.") + "available_states", { order: state.selected }).then((r) => {
				frappe.prompt(
					{ fieldname: "state", fieldtype: "Select", label: __("Стан"), options: (r.message || []).join("\n"), reqd: 1 },
					(v) => frappe.call(commands + "run_command", { ...args, state: v.state }).then(done),
					__("Змінити стан")
				);
			});
			return;
		}
		if (command === "create_order") args.counterparty = state.filters.counterparty;
		frappe.call(commands + "run_command", args).then(done);
	}

	function load_commands() {
		frappe.call(commands + "available_commands", { order: state.selected }).then((r) => render_commands(r.message));
	}

	function select_order(name) {
		state.selected = name;
		list_area.find("tr").removeClass("active");
		list_area.find(`tr[data-name="${name}"]`).addClass("active");
		frappe.call(method + "get_order_panel", { name: name }).then((r) => {
			render_panel(r.message || {});
			load_commands();
		});
	}

	function refresh() {
		frappe.call(method + "get_workplace", { filters: state.filters }).then((r) => {
			const data = r.message || { orders: [], totals: {} };
			render_totals(data.totals, common_currency(data.orders) || data.currency);
			render_list(data.orders);
			body.attr("data-orders", data.orders.length);
			if (state.selected && data.orders.some((o) => o.name === state.selected)) {
				select_order(state.selected);
			} else {
				state.selected = null;
				panel_area.empty();
			}
		});
	}

	frappe.call(commands + "command_labels").then((r) => (state.labels = r.message || {}));
	page.add_inner_button(__("Створити замовлення"), () => run("create_order"));
	frappe.call(method + "get_filters").then((r) => {
		(r.message || []).forEach((p) => {
			const field = page.add_field({
				fieldname: p.fieldname,
				fieldtype: p.fieldtype,
				options: p.options,
				label: __(p.label),
				reqd: p.reqd,
				change: () => {
					state.filters[p.fieldname] = field.get_value();
					refresh();
				},
			});
		});
		page.set_primary_action(__("Оновити"), refresh);
		refresh();
	});
	wrapper.sales_manager_workplace = { state, refresh, select_order };
};
