// GRO-321: red cash gap, orange overdue payments, balance chart, Excel/PDF export, control ratios.
const PCR = "beeone_app.money.report.payment_calendar_report.payment_calendar_report.";
const TONE_COLORS = { red: "#a50e0e", orange: "#e65100" };

frappe.query_reports["Payment Calendar Report"] = {
    // T-2804: the tree is open to the cash flow item (the groups «Надходження» / «Витрати» and their items); the
    // counterparties and the documents are under the level buttons 3 and 4
    initial_depth: 1,
    formatter(value, row, column, data, default_formatter) {
        // T-2801: the tree of the table indents the levels itself; an own padding pushed the label (a block of the
        // default formatter) onto a second line under the toggle, above the amounts of the row
        const html = default_formatter(value, row, column, data);
        const tone = data && data.tones && data.tones[column.fieldname];
        if (tone && TONE_COLORS[tone]) {
            // the orange is explained by the legend over the table (the application has no tooltips: no_tooltips.js);
            // a screen reader reads the overdue part
            const label =
                tone === "orange" && data.overdue_amount
                    ? ` aria-label="${frappe.utils.escape_html(`${PCR_OVERDUE}: ${format_currency(data.overdue_amount)}`)}"`
                    : "";
            return `<div style="color: ${TONE_COLORS[tone]}"${label}>${html}</div>`;
        }
        return html;
    },
    // T-2804: the column «Показник» is as wide as its longest name (at most half of the table), the period columns
    // share the rest of the width
    after_datatable_render(datatable) {
        stretch_periods(datatable);
    },
    onload(report) {
        pcr_report = report;
        // T-2804: the chart of the report is compact and by days (pcr_chart of the server), drawn here; the cards and
        // the chart share one band over the table, so the table keeps most of the window
        const render_chart = report.render_chart.bind(report);
        report.render_chart = function (options) {
            if (!(options && options.pcr_chart)) return render_chart(options);
            this.destroy_chart();
            top_band(this);
            this.$chart.show();
            const draw = () => draw_balance_chart(this.$chart[0], options.pcr_chart, chart_height(this));
            this.pcr_draw = draw;
            draw();
        };
        report.page.add_inner_button(__("What if…"), () => open_scenario(report), __("Scenario"));
        report.page.add_inner_button(__("Reset scenario"), () => set_scenario(report, null), __("Scenario"));
        report.page.add_inner_button(__("Excel"), () => export_file(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => export_file(report, "pdf"), __("Export"));
        report.page.add_inner_button(
            __("Verify"),
            () =>
                frappe.call({ method: PCR + "verify", args: { filters: report.get_values() } }).then((r) => {
                    const result = r.message || {};
                    const failed = (result.checks || []).filter((c) => !c.ok);
                    if (result.ok) {
                        frappe.msgprint(__("Control ratios are met"));
                    } else {
                        const lines = failed.map(
                            (c) => `${frappe.utils.escape_html(c.check)} ${frappe.utils.escape_html(c.period || "")}: ${c.expected} ≠ ${c.actual}`
                        );
                        frappe.msgprint({ title: __("Control ratios are broken"), indicator: "red", message: lines.join("<br>") });
                    }
                }),
            __("Check")
        );
    },
};

// T-2801: the calendar looks ahead — today … today + 30 days by default (get_default_filters), in the accounting currency. The filters come from the
// report JSON and are put on these settings later; the period defaults are added to them then, so the shell does not
// fill the empty period with «from the start of the month to today» (beeone_report_defaults.js).
const PCR_DEFAULT_DAYS = 30;
(function (settings) {
    let filters;
    Object.defineProperty(settings, "filters", {
        configurable: true,
        enumerable: true,
        get: () => filters,
        set(value) {
            filters = (value || []).map((df) => {
                if (df.fieldname === "period_from") return { ...df, default: frappe.datetime.get_today() };
                if (df.fieldname === "period_to") {
                    return { ...df, default: frappe.datetime.add_days(frappe.datetime.get_today(), PCR_DEFAULT_DAYS) };
                }
                if (df.fieldname === "currency" && !df.default) {
                    // the summary shows the currency of the report: an empty one gave «$»
                    const currency = (frappe.boot.beeone_settings || {}).accounting_currency;
                    return currency ? { ...df, default: currency } : df;
                }
                return df;
            });
        },
    });
})(frappe.query_reports["Payment Calendar Report"]);

const PCR_MIN_PERIOD_WIDTH = 110;
const PCR_MIN_LABEL_WIDTH = 300;
let pcr_report = null;

// the cards (report summary) and the chart side by side; the band is made once per report page, the platform keeps
// filling its elements; a change of the width (a window maximized) draws the chart and the columns again
function top_band(report) {
    if (report.pcr_band) return;
    add_chart_style();
    report.page.wrapper.addClass("pcr-page");
    report.pcr_band = $('<div class="pcr-top"></div>').insertBefore(report.$summary);
    // the line of the legend (the report message) goes under the chart
    const side = $('<div class="pcr-side"></div>').append(report.$chart, report.$report_message);
    report.pcr_band.append(report.$summary, side);
    if (window.ResizeObserver) {
        let width = 0;
        const redraw = frappe.utils.debounce(() => {
            const now = report.pcr_band[0].clientWidth;
            if (!now || now === width) return;
            width = now;
            report.pcr_draw && report.pcr_draw();
            if (report.datatable) stretch_periods(report.datatable);
            report.bo_fit_height && report.bo_fit_height();
        }, 80);
        new ResizeObserver(redraw).observe(report.pcr_band[0]);
    }
}
// the tooltip of an orange cell (the report is in Ukrainian, as its server labels)
const PCR_OVERDUE = "Прострочено";

// the width the names of the rows need: the text in the bold font of a group, the indent of the tree (20 px a level),
// the toggle and the paddings of the cell
function label_width(datatable) {
    const rows = datatable.datamanager.data || [];
    const cell = datatable.wrapper.querySelector(".dt-scrollable .dt-cell__content");
    const style = cell ? getComputedStyle(cell) : null;
    const canvas = label_width.canvas || (label_width.canvas = document.createElement("canvas"));
    const ctx = canvas.getContext("2d");
    ctx.font = `600 ${style ? style.fontSize : "13px"} ${style ? style.fontFamily : "sans-serif"}`;
    const spacing = style ? parseFloat(style.letterSpacing) || 0 : 0;
    let widest = 0;
    for (const row of rows) {
        const text = String((row && row.label) || "");
        widest = Math.max(widest, cint(row && row.indent) * 20 + ctx.measureText(text).width + spacing * text.length);
    }
    return Math.ceil(widest) + 48;
}

function stretch_periods(datatable) {
    const wrapper = datatable && datatable.wrapper;
    if (!wrapper || !wrapper.clientWidth) return;
    const columns = datatable.getColumns();
    const periods = columns.filter((c) => (c.id || "").startsWith("p_"));
    const label = columns.find((c) => c.id === "label");
    if (!periods.length || !label) return;
    const widths = new Map();
    widths.set(label, Math.max(PCR_MIN_LABEL_WIDTH, Math.min(label_width(datatable), Math.floor(wrapper.clientWidth / 2))));
    const fixed = columns
        .filter((c) => !periods.includes(c))
        .reduce((sum, c) => sum + (widths.has(c) ? widths.get(c) : cint(c.width) || 0) + 1, 0);
    // the vertical scroll bar and the borders
    const room = wrapper.clientWidth - fixed - 20;
    const width = Math.max(PCR_MIN_PERIOD_WIDTH, Math.floor(room / periods.length) - 1);
    periods.forEach((c) => widths.set(c, width));
    const changed = [...widths].filter(([c, w]) => cint(c.width) !== w);
    if (!changed.length) return;
    changed.forEach(([c, w]) => datatable.datamanager.updateColumn(c.colIndex, { width: w }));
    datatable.style.refreshColumnWidth();
}

// at most a quarter of the window (of the shell window the report is in), 120…180 px: the table keeps the most of it
function chart_height(report) {
    const area = report.$report.closest(".bo-win-body")[0];
    const height = area ? area.clientHeight : window.innerHeight;
    return Math.max(120, Math.min(PCR_CHART_HEIGHT, Math.floor(height * 0.25)));
}
const PCR_CHART_HEIGHT = 160;

// 1 541 551 -> «1,5 млн ₴», 350 000 -> «350 тис. ₴» (the units come from the server)
function axis_money(value, data) {
    const a = Math.abs(value);
    const labels = data.labels || {};
    const unit = (data.currency && get_currency_symbol(data.currency)) || "₴";
    if (a >= 1e6) return `${format_number(value / 1e6, null, a >= 1e7 ? 0 : 1)} ${labels.million || "млн"} ${unit}`;
    if (a >= 1e3) return `${format_number(value / 1e3, null, 0)} ${labels.thousand || "тис."} ${unit}`;
    return `${format_number(value, null, 0)} ${unit}`;
}

function nice_step(span) {
    const raw = span / 4 || 1;
    const p = Math.pow(10, Math.floor(Math.log10(raw)));
    return [1, 2, 2.5, 5, 10].map((k) => k * p).find((k) => k >= raw);
}

// light and dark theme: the colours are the variables of the theme
function add_chart_style() {
    if (document.getElementById("pcr-chart-style")) return;
    const style = document.createElement("style");
    style.id = "pcr-chart-style";
    style.textContent = `
        .pcr-top { display: flex; gap: 12px; align-items: stretch; margin: 0 1rem 8px; }
        .pcr-top > .report-summary { flex: 0 0 600px; margin: 0; padding: 8px 12px; display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px 12px; align-content: center; }
        .pcr-top > .report-summary .summary-item { margin: 0; min-width: 0; max-width: none; height: auto; }
        .pcr-top > .report-summary .summary-item:only-child { grid-column: 1 / -1; }
        .pcr-top > .report-summary .summary-label { text-align: left; font-size: 12px; line-height: 16px; white-space: normal; }
        .pcr-top > .report-summary .summary-value { font-size: var(--text-lg, 16px); line-height: 22px; text-align: left;
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .pcr-top > .pcr-side { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; }
        .pcr-top .chart-wrapper { margin: 0; padding: 0; }
        .pcr-top .form-message { margin: 2px 0 0; padding: 0 0 0 86px; }
        .pcr-chart { margin: 0; }
        .pcr-chart svg { display: block; overflow: visible; }
        .pcr-grid { stroke: var(--border-color, #e2e6ea); stroke-width: 1; }
        .pcr-axis { fill: var(--text-muted, #6c7680); font-size: 11px; }
        .pcr-zero { stroke: var(--text-color, #1f272e); stroke-width: 1.5; stroke-dasharray: 4 3; }
        .pcr-line { fill: none; stroke: var(--bo-accent, #2f54eb); stroke-width: 2; stroke-linejoin: round; }
        .pcr-line-down { stroke: var(--bo-rt-neg, #c0262d); }
        .pcr-area-up { fill: var(--bo-accent, #2f54eb); opacity: 0.08; }
        .pcr-area-down { fill: var(--bo-rt-neg, #c0262d); opacity: 0.25; }
        .pcr-cross { stroke: var(--text-muted, #6c7680); stroke-width: 1; pointer-events: none; }
        .pcr-hit { fill: transparent; }
        .pcr-mark line { stroke: var(--bo-rt-neg, #c0262d); stroke-width: 1; stroke-dasharray: 2 3; pointer-events: none; }
        .pcr-mark circle { fill: var(--bo-rt-neg, #c0262d); stroke: var(--card-bg, #fff); stroke-width: 2; }
        .pcr-mark-text { fill: var(--bo-rt-neg, #c0262d); font-size: 12px; font-weight: 600; paint-order: stroke;
            stroke: var(--card-bg, #fff); stroke-width: 3px; }
        .pcr-mark-first circle { fill: var(--card-bg, #fff); stroke: var(--bo-rt-neg, #c0262d); }
        .pcr-tip { position: absolute; pointer-events: none; padding: 4px 8px; font-size: 12px; white-space: nowrap;
            background: var(--card-bg, #fff); color: var(--text-color, #1f272e); border: 1px solid var(--border-color, #e2e6ea);
            border-radius: 6px; box-shadow: var(--shadow-sm, 0 1px 3px rgba(0, 0, 0, 0.15)); }
        .pcr-tip .pcr-neg { color: var(--bo-rt-neg, #c0262d); }
    `;
    document.head.appendChild(style);
}

// The balance at the end of every day: a line, the zero line, the part below zero red, the marks of the first and the
// deepest gap (a tooltip «дата, сума»), a crosshair with the balance of the day under the pointer. Plain SVG.
function draw_balance_chart(wrapper, data, height) {
    add_chart_style();
    const esc = frappe.utils.escape_html;
    const SVG = "http://www.w3.org/2000/svg";
    const values = data.balances || [];
    const dates = data.dates || [];
    if (!values.length) return;
    const width = Math.max(320, wrapper.clientWidth || 800);
    const pad = { left: 86, right: 12, top: 10, bottom: 20 };
    const low = Math.min(0, ...values);
    const high = Math.max(0, ...values);
    const step = nice_step(high - low);
    const y_min = Math.floor(low / step) * step;
    const y_max = Math.max(Math.ceil(high / step) * step, y_min + step);
    const plot_w = width - pad.left - pad.right;
    const plot_h = height - pad.top - pad.bottom;
    const x = (i) => pad.left + (values.length > 1 ? (i * plot_w) / (values.length - 1) : plot_w / 2);
    const y = (v) => pad.top + ((y_max - v) * plot_h) / (y_max - y_min);
    const zero = y(0);
    const id = "pcr" + Math.random().toString(36).slice(2, 8);
    // «YYYY-MM-DD» -> «DD.MM.YYYY» (the axis shows «DD.MM»)
    const day = (s) => `${s.slice(8, 10)}.${s.slice(5, 7)}.${s.slice(0, 4)}`;
    const money = (v) => format_currency(v, data.currency);

    const points = values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
    const area = `M${x(0).toFixed(1)},${zero.toFixed(1)} L${points.split(" ").join(" L")} L${x(values.length - 1).toFixed(1)},${zero.toFixed(1)} Z`;
    let grid = "";
    for (let v = y_min; v <= y_max + step / 2; v += step) {
        grid += `<line class="pcr-grid" x1="${pad.left}" x2="${width - pad.right}" y1="${y(v)}" y2="${y(v)}"></line>
            <text class="pcr-axis" x="${pad.left - 6}" y="${y(v) + 4}" text-anchor="end">${esc(axis_money(v, data))}</text>`;
    }
    const ticks = Math.min(values.length, Math.max(2, Math.floor(plot_w / 90)));
    let x_labels = "";
    for (let k = 0; k < ticks; k++) {
        const i = Math.round((k * (values.length - 1)) / Math.max(1, ticks - 1));
        x_labels += `<text class="pcr-axis" x="${x(i)}" y="${height - 5}" text-anchor="${k === 0 ? "start" : k === ticks - 1 ? "end" : "middle"}">${esc(day(dates[i]).slice(0, 5))}</text>`;
    }
    // the marks of the first and the deepest gap: a point and its caption «назва: дата, сума» (one caption when both
    // are the same day); the panel of the crosshair names them too
    const titles = data.labels || {};
    const by_day = {};
    (data.marks || []).forEach((m) => {
        if (dates.indexOf(m.date) < 0) return;
        (by_day[m.date] = by_day[m.date] || { ...m, names: [] }).names.push(titles[m.kind] || "");
    });
    const captions = {};
    const marks = Object.values(by_day)
        .map((m) => {
            const i = dates.indexOf(m.date);
            const text = `${m.names.join(" · ")}: ${day(m.date)}, ${money(m.balance)}`;
            captions[i] = m.names.join(" · ");
            const right = x(i) + 8 + 7 * text.length > width - pad.right;
            const ty = Math.min(Math.max(y(m.balance) + 4, pad.top + 10), height - pad.bottom - 4);
            return `<g class="pcr-mark pcr-mark-${m.kind}">
                <line x1="${x(i)}" x2="${x(i)}" y1="${pad.top}" y2="${height - pad.bottom}"></line>
                <circle cx="${x(i)}" cy="${y(m.balance)}" r="5"></circle>
                <text class="pcr-mark-text" x="${right ? x(i) - 9 : x(i) + 9}" y="${ty}" text-anchor="${right ? "end" : "start"}">${esc(text)}</text></g>`;
        })
        .join("");
    wrapper.innerHTML = `<div class="pcr-chart" style="position: relative; height: ${height}px">
        <svg xmlns="${SVG}" width="${width}" height="${height}" role="img" aria-label="${esc((data.labels || {}).title || "")}">
            <defs>
                <clipPath id="${id}-up"><rect x="0" y="0" width="${width}" height="${zero}"></rect></clipPath>
                <clipPath id="${id}-down"><rect x="0" y="${zero}" width="${width}" height="${Math.max(0, height - zero)}"></rect></clipPath>
            </defs>
            ${grid}
            <path class="pcr-area-up" d="${area}" clip-path="url(#${id}-up)"></path>
            <path class="pcr-area-down" d="${area}" clip-path="url(#${id}-down)"></path>
            <polyline class="pcr-line" points="${points}" clip-path="url(#${id}-up)"></polyline>
            <polyline class="pcr-line pcr-line-down" points="${points}" clip-path="url(#${id}-down)"></polyline>
            <line class="pcr-zero" x1="${pad.left}" x2="${width - pad.right}" y1="${zero}" y2="${zero}"></line>
            ${x_labels}
            ${marks}
            <line class="pcr-cross" y1="${pad.top}" y2="${height - pad.bottom}" style="display: none"></line>
            <rect class="pcr-hit" x="${pad.left}" y="${pad.top}" width="${plot_w}" height="${plot_h}"></rect>
        </svg>
        <div class="pcr-tip" style="display: none"></div>
    </div>`;
    const svg = wrapper.querySelector("svg");
    const cross = svg.querySelector(".pcr-cross");
    const tip = wrapper.querySelector(".pcr-tip");
    svg.querySelector(".pcr-hit").addEventListener("mousemove", (e) => {
        const box = svg.getBoundingClientRect();
        const i = Math.max(0, Math.min(values.length - 1, Math.round(((e.clientX - box.left - pad.left) * (values.length - 1)) / plot_w)));
        cross.setAttribute("x1", x(i));
        cross.setAttribute("x2", x(i));
        cross.style.display = "";
        const caption = captions[i] ? `<div class="pcr-neg">${esc(captions[i])}</div>` : "";
        tip.innerHTML = `${caption}${esc(day(dates[i]))}<br><b class="${values[i] < 0 ? "pcr-neg" : ""}">${esc(money(values[i]))}</b>`;
        tip.style.display = "";
        const left = x(i) + 10 + 160 > width ? x(i) - 170 : x(i) + 10;
        tip.style.left = `${left}px`;
        tip.style.top = `${pad.top}px`;
    });
    svg.querySelector(".pcr-hit").addEventListener("mouseleave", () => {
        cross.style.display = "none";
        tip.style.display = "none";
    });
}

function export_file(report, file_type) {
    open_url_post(frappe.request.url, { cmd: PCR + "export_file", filters: JSON.stringify(report.get_values()), file_type });
}

// T-2789: the scenario «що як» — a temporary move of a date / exclusion of a row; the documents stay as they are.
function current_scenario(report) {
    try {
        return JSON.parse(report.get_filter_value("scenario") || "{}");
    } catch (e) {
        return {};
    }
}

function set_scenario(report, scenario) {
    const empty = !scenario || (!Object.keys(scenario.move || {}).length && !(scenario.exclude || []).length);
    report.set_filter_value("scenario", empty ? "" : JSON.stringify(scenario));
    report.refresh();
}

function open_scenario(report) {
    frappe.call({ method: PCR + "plan_items", args: { filters: report.get_values() } }).then((r) => {
        const rows = r.message || [];
        const dialog = new frappe.ui.Dialog({
            title: __("What if…"),
            size: "extra-large",
            fields: [
                {
                    fieldname: "items",
                    fieldtype: "Table",
                    cannot_add_rows: true,
                    cannot_delete_rows: true,
                    in_place_edit: true,
                    data: rows.map((x) => ({ ...x, new_date: x.moved_to || "", exclude: x.excluded })),
                    fields: [
                        { fieldname: "payment_date", fieldtype: "Date", label: __("Date"), in_list_view: 1, read_only: 1, columns: 1 },
                        { fieldname: "source_label", fieldtype: "Data", label: __("Source"), in_list_view: 1, read_only: 1, columns: 2 },
                        { fieldname: "document", fieldtype: "Data", label: __("Document"), in_list_view: 1, read_only: 1, columns: 2 },
                        { fieldname: "amount", fieldtype: "Currency", label: __("Amount"), in_list_view: 1, read_only: 1, columns: 1 },
                        { fieldname: "new_date", fieldtype: "Date", label: __("New date"), in_list_view: 1, columns: 1 },
                        { fieldname: "exclude", fieldtype: "Check", label: __("Exclude"), in_list_view: 1, columns: 1 },
                    ],
                },
            ],
            primary_action_label: __("Apply"),
            primary_action(values) {
                const scenario = { move: {}, exclude: [] };
                (values.items || []).forEach((x) => {
                    if (x.exclude) scenario.exclude.push(x.key);
                    else if (x.new_date && x.new_date !== x.payment_date) scenario.move[x.key] = x.new_date;
                });
                dialog.hide();
                set_scenario(report, scenario);
            },
            secondary_action_label: __("Create request / move date"),
            secondary_action() {
                const picked = (dialog.fields_dict.items.grid.get_selected_children() || [])[0];
                if (!picked) {
                    frappe.msgprint(__("Select a row"));
                    return;
                }
                frappe
                    .call({ method: PCR + "create_request", args: { key: picked.key, payment_date: picked.new_date || null, filters: report.get_values() } })
                    .then((res) => {
                        const m = res.message;
                        if (!m) return;
                        if (m.name) frappe.set_route("Form", m.doctype, m.name);
                        else frappe.new_doc(m.doctype, m.values);
                    });
            },
        });
        dialog.show();
    });
}
