// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

// «Робоче місце працівника складу» — копія обробки 1С користувача (docs/склад/робоче-місце-працівника-складу.md):
// вкладки «Реалізація» і «Надходження», період з … по … і «Оновити», таблиця документів (колонки й ширини — як у 1С),
// праворуч команди. Подвійний клік (або Enter) відкриває документ.
const SKW = "beeone_app.inventory.page.storekeeper_workplace.storekeeper_workplace.";
const SKW_PRINT = { skladska: "skladska", ttn: "ttn" };
const SKW_STATUSES = [
	["goods_accepted", "Прийнятий"],
	["goods_accepted_with_clarification", "Прийнятий з уточненням"],
	["goods_not_accepted", "Не прийнятий"],
];

const SKW_CSS = `
.skw { display: flex; flex-direction: column; gap: 10px; }
.skw-tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--bo-border, var(--border-color)); }
.skw-tab { border: 0; background: none; padding: 8px 14px; margin-bottom: -1px; border-bottom: 2px solid transparent;
	color: var(--bo-text-2, var(--text-muted)); font-weight: 500; }
.skw-tab.is-on { color: var(--bo-text, var(--text-color)); border-bottom-color: var(--bo-accent, var(--primary)); }
.skw-body { display: flex; gap: 12px; align-items: stretch; height: calc(100vh - 210px); min-height: 360px; }
.skw-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.skw-period { display: flex; align-items: center; gap: 8px; min-height: 32px; }
.skw-period-label { color: var(--bo-text-2, var(--text-muted)); font-size: 13px; line-height: 32px; }
.skw-period .skw-from, .skw-period .skw-to { width: 140px; }
.skw-period .frappe-control, .skw-period .form-group, .skw-period .control-input-wrapper { margin: 0 !important; padding: 0; }
.skw-period .control-label, .skw-period .help-box, .skw-period .clearfix { display: none !important; }
.skw-period input.form-control { height: 32px; margin: 0; }
.skw-period .skw-dash { color: var(--bo-text-3, var(--text-muted)); }
.skw-refresh { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px; padding: 0;
	border-radius: 8px; }
.skw-hint { margin-left: 8px; font-size: 12px; }
.skw-table-wrap { flex: 1; overflow: auto; border: 1px solid var(--bo-border, var(--border-color)); border-radius: 8px;
	background: var(--bo-surface, var(--card-bg)); }
.skw-table { width: 100%; table-layout: fixed; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
.skw-table th { position: sticky; top: 0; z-index: 1; background: var(--bo-th-band, var(--subtle-fg)); color: var(--bo-text, var(--text-color));
	font-weight: 500; text-align: left; padding: 5px 6px; border-bottom: 1px solid var(--bo-border, var(--border-color));
	white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.skw-table td { padding: 4px 6px; border-bottom: 1px solid var(--bo-row-line, #f1f5f9); white-space: nowrap; overflow: hidden;
	text-overflow: ellipsis; cursor: default; }
.skw-table td.r { text-align: right; } .skw-table td.c { text-align: center; }
.skw-table tbody tr:nth-child(even) td { background: var(--bo-zebra, #fafbfd); }
.skw-table tbody tr:hover td { background: var(--bo-surface-2, #f4f6fa); }
.skw-table tbody tr.is-sel td { background: color-mix(in srgb, var(--bo-accent, #2f54eb) 18%, var(--bo-surface, #fff)); }
.skw-table tbody tr.is-draft td { color: var(--bo-text-3, var(--text-muted)); font-style: italic; }
.skw-side { width: 170px; display: flex; flex-direction: column; justify-content: space-between; gap: 8px; }
.skw-buttons, .skw-bottom { display: flex; flex-direction: column; gap: 8px; }
.skw-btn { height: 64px; border: 1px solid var(--bo-border, var(--border-color)); border-radius: 10px;
	background: var(--bo-surface, var(--card-bg)); font-size: 15px; font-weight: 600; color: var(--bo-text, var(--text-color));
	transition: background 0.12s, border-color 0.12s, transform 0.08s; }
.skw-btn:hover { border-color: var(--bo-accent, var(--primary)); background: color-mix(in srgb, var(--bo-accent, #2f54eb) 8%, var(--bo-surface, #fff)); }
.skw-btn:active { transform: scale(0.98); }
`;

frappe.pages["storekeeper-workplace"].on_page_load = function (wrapper) {
	frappe.dom.set_style(SKW_CSS, "storekeeper-workplace");
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Робоче місце працівника складу"), single_column: true });
	const $root = $(`<div class="skw"></div>`).appendTo(page.body);
	const fmt_date = (v) => (v ? frappe.datetime.str_to_user(v).split(" ")[0] : "");
	const fmt_time = (v) => (v ? String(v).slice(0, 5) : "");
	const fmt_dt = (d, t) => (d ? `${fmt_date(d)} ${t ? String(t).slice(0, 8) : ""}`.trim() : "");
	const money = (v) => format_number(v || 0, null, 2);
	const esc = frappe.utils.escape_html;

	// columns: [label, width (1С), value(row), align]
	const TABS = {
		shipments: {
			label: "Реалізація",
			method: "get_shipments",
			doctype: "Sales Shipment",
			columns: [
				["Дата відвантаження", 100, (r) => fmt_date(r.shipment_date)],
				["Час", 100, (r) => fmt_time(r.shipment_time)],
				["Дата", 100, (r) => fmt_dt(r.posting_date, r.posting_time)],
				["Номер", 100, (r) => r.number],
				["Контрагент", 100, (r) => r.counterparty],
				["Сума документа", 100, (r) => money(r.document_amount), "right"],
				["Валюта документа", 100, (r) => r.currency],
				["Відвантажив", 100, (r) => (r.shipped ? "✓" : ""), "center"],
				["Автомобіль", 100, (r) => r.vehicle],
				["Водій", 100, (r) => r.driver],
				["Оплата", 72, (r) => (r.payment_kind ? __(r.payment_kind) : "")],
				["Коментар для складу", 234, (r) => r.warehouse_comment],
				// у 1С колонка «Склад» цієї вкладки показує коментар комірника
				["Склад", 155, (r) => r.storekeeper_comment],
			],
			buttons: [
				["Друк складської", () => print_doc(SKW_PRINT.skladska)],
				["Відвантажено", () => mark_shipped()],
				["Друк ТТН", () => print_doc(SKW_PRINT.ttn)],
				["Додати коментар", () => add_comment()],
			],
			bottom: [["Звіт за товарами", () => stock_report()]],
		},
		receipts: {
			label: "Надходження",
			method: "get_receipts",
			doctype: "Purchase Receipt",
			columns: [
				["Дата", 100, (r) => fmt_dt(r.posting_date, r.posting_time)],
				["Номер", 118, (r) => r.number],
				["Контрагент", 111, (r) => r.counterparty],
				["Сума документа", 135, (r) => money(r.document_amount), "right"],
				["Валюта документа", 57, (r) => r.currency],
				["Склад", 182, (r) => r.warehouse],
				["Статус", 100, (r) => (r.receipt_status ? __(r.receipt_status) : "")],
			],
			buttons: [["Статус", () => set_status()]],
			bottom: [],
		},
	};
	const state = { tab: "shipments", rows: { shipments: [], receipts: [] }, selected: {}, period: {}, warehouses: [] };

	$root.html(`
		<div class="skw-tabs" role="tablist">
			${Object.entries(TABS).map(([k, t]) => `<button type="button" class="skw-tab" data-tab="${k}" role="tab">${__(t.label)}</button>`).join("")}
		</div>
		<div class="skw-body">
			<div class="skw-main">
				<div class="skw-period">
					<span class="skw-period-label">${__("Період")}</span><div class="skw-from"></div>
					<span class="skw-dash">—</span><div class="skw-to"></div>
					<button type="button" class="btn btn-default skw-refresh" aria-label="${__("Оновити")}">${frappe.utils.icon("refresh-cw", "sm")}</button>
					<span class="skw-hint text-muted"></span>
				</div>
				<div class="skw-table-wrap"><table class="skw-table"><colgroup></colgroup><thead></thead><tbody></tbody></table></div>
			</div>
			<div class="skw-side"><div class="skw-buttons"></div><div class="skw-bottom"></div></div>
		</div>`);

	const from = frappe.ui.form.make_control({ parent: $root.find(".skw-from"), df: { fieldtype: "Date", fieldname: "from" }, render_input: true });
	const to = frappe.ui.form.make_control({ parent: $root.find(".skw-to"), df: { fieldtype: "Date", fieldname: "to" }, render_input: true });
	[from, to].forEach((c) => c.$input.on("change", () => {
		state.period[state.tab] = [from.get_value(), to.get_value()];
	}));

	function selected_row() {
		const name = state.selected[state.tab];
		return (state.rows[state.tab] || []).find((r) => r.name === name);
	}

	function draw() {
		const tab = TABS[state.tab];
		$root.find(".skw-tab").each(function () { $(this).toggleClass("is-on", this.dataset.tab === state.tab); });
		const [f, t] = state.period[state.tab] || [];
		from.set_input(f); to.set_input(t);
		const total = 44 + tab.columns.reduce((s, c) => s + c[1], 0);
		const pct = (w) => `${((w / total) * 100).toFixed(2)}%`;
		$root.find("colgroup").html(`<col style="width:${pct(44)}">` + tab.columns.map((c) => `<col style="width:${pct(c[1])}">`).join(""));
		$root.find("thead").html(`<tr><th>N</th>${tab.columns.map((c) => `<th>${esc(__(c[0]))}</th>`).join("")}</tr>`);
		const rows = state.rows[state.tab] || [];
		$root.find("tbody").html(rows.map((r, i) => `<tr data-name="${esc(r.name)}" class="${r.name === state.selected[state.tab] ? "is-sel" : ""}${r.docstatus === 0 ? " is-draft" : ""}" tabindex="-1">
			<td class="r">${i + 1}</td>${tab.columns.map((c) => `<td class="${c[3] === "right" ? "r" : c[3] === "center" ? "c" : ""}">${esc(String(c[2](r) ?? ""))}</td>`).join("")}</tr>`).join(""));
		$root.find(".skw-hint").text(state.warehouses.length ? "" : __("Не задано «Склади місця комірника» в налаштуваннях HiveFirm (Запаси)"));
		$root.find(".skw-buttons").html(tab.buttons.map((b, i) => `<button type="button" class="skw-btn" data-b="${i}">${esc(__(b[0]))}</button>`).join(""));
		$root.find(".skw-bottom").html(tab.bottom.map((b, i) => `<button type="button" class="skw-btn" data-bottom="${i}">${esc(__(b[0]))}</button>`).join(""));
	}

	function refresh() {
		const tab = state.tab;
		const [f, t] = state.period[tab] || [];
		return frappe.xcall(SKW + TABS[tab].method, { date_from: f, date_to: t }).then((rows) => {
			state.rows[tab] = rows || [];
			if (!state.rows[tab].some((r) => r.name === state.selected[tab])) state.selected[tab] = (state.rows[tab][0] || {}).name;
			draw();
		});
	}

	function need_row() {
		const row = selected_row();
		if (!row) frappe.msgprint(__("Не вибрано документ"));
		return row;
	}

	function print_doc(form) {
		const row = need_row();
		if (!row) return;
		// друкована форма 1 в 1 з макетом 1С (beeone_app.inventory.storekeeper_prints): окрема сторінка з автодруком
		const url = `/api/method/beeone_app.inventory.storekeeper_prints.print_page?name=${encodeURIComponent(row.name)}&form=${form}`;
		window.open(url, "_blank");
	}

	function mark_shipped() {
		const row = selected_row();
		if (!row) return;
		frappe.xcall(SKW + "mark_shipped", { name: row.name }).then(() => {
			row.shipped = 1;
			draw();
		});
	}

	function add_comment() {
		const row = selected_row();
		if (!row) return;
		const d = new frappe.ui.Dialog({
			title: __("Коментар"),
			fields: [{ fieldtype: "Small Text", fieldname: "text", default: row.storekeeper_comment || "" }],
			primary_action_label: __("Записати"),
			primary_action(values) {
				frappe.xcall(SKW + "set_comment", { name: row.name, text: values.text || "" }).then((text) => {
					row.storekeeper_comment = text;
					d.hide();
					draw();
				});
			},
		});
		d.show();
	}

	function set_status() {
		const row = need_row();
		if (!row) return;
		const d = new frappe.ui.Dialog({
			title: __("Оберіть статус"),
			fields: [{
				fieldtype: "Select", fieldname: "status", reqd: 1, default: row.receipt_status || SKW_STATUSES[0][0],
				options: SKW_STATUSES.map(([value, label]) => ({ value, label: __(label) })),
			}],
			primary_action_label: __("OK"),
			primary_action(values) {
				frappe.xcall(SKW + "set_receipt_status", { name: row.name, status: values.status }).then((status) => {
					row.receipt_status = status;
					d.hide();
					draw();
				});
			},
		});
		d.show();
	}

	function stock_report() {
		// 1С: довільний звіт «Товари на складі (основний склад)» — залишки номенклатури складу на сьогодні
		const today = frappe.datetime.get_today();
		frappe.route_options = { date_from: today, date_to: today, warehouse: state.warehouses.slice(0, 1), only_nonzero: 1 };
		frappe.set_route("query-report", "Stock Balance Report");
	}

	function open_doc(name) {
		frappe.set_route("Form", TABS[state.tab].doctype, name);
	}

	$root.on("click", ".skw-tab", function () {
		state.tab = this.dataset.tab;
		// 1С: при переході на «Реалізацію» період знову «вчора — сьогодні» і список оновлюється
		if (state.tab === "shipments") state.period.shipments = state.defaults.shipments.slice();
		draw();
		refresh();
	});
	$root.on("click", ".skw-refresh", () => refresh());
	$root.on("click", "tbody tr", function () {
		state.selected[state.tab] = this.dataset.name;
		$root.find("tbody tr").removeClass("is-sel");
		$(this).addClass("is-sel");
	});
	$root.on("dblclick", "tbody tr", function () { open_doc(this.dataset.name); });
	$root.on("keydown", "tbody tr", function (e) { if (e.key === "Enter") open_doc(this.dataset.name); });
	$root.on("click", "[data-b]", function () { TABS[state.tab].buttons[+this.dataset.b][1](); });
	$root.on("click", "[data-bottom]", function () { TABS[state.tab].bottom[+this.dataset.bottom][1](); });

	frappe.xcall(SKW + "defaults").then((d) => {
		state.defaults = d;
		state.warehouses = d.warehouses || [];
		state.period = { shipments: d.shipments.slice(), receipts: d.receipts.slice() };
		draw();
		// 1С: при відкритті обидва списки заповнюються
		refresh().then(() => frappe.xcall(SKW + "get_receipts", { date_from: d.receipts[0], date_to: d.receipts[1] })).then((rows) => {
			if (rows) state.rows.receipts = rows;
		});
	});
};
