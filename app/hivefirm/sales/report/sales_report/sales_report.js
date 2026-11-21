// PRD-173: double-click drill-down, tones (negatives, group levels, «⚠» of an uncalculated cost), header,
// Excel/PDF export and the correctness check of the Sales Report.
const SALES_REPORT_METHOD = "hivefirm.sales.report.sales_report.drilldown";
const SALES_REPORT_TONE_STEPS = 8;

function sales_report_fill(step) {
    if (!step) return null;
    const channel = Math.floor(255 - (55 * step) / SALES_REPORT_TONE_STEPS + 0.5);
    return `rgb(${channel}, ${channel}, ${channel})`;
}

frappe.query_reports["Sales Report"] = {
    onload(report) {
        // the period of a report by default: from the first day of the current month to today (PRD-14-1)
        if (!report.get_filter_value("date_from")) report.set_filter_value("date_from", frappe.datetime.month_start());
        if (!report.get_filter_value("date_to")) report.set_filter_value("date_to", frappe.datetime.get_today());
        report.page.add_inner_button(__("Excel"), () => sales_report_export(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => sales_report_export(report, "pdf"), __("Export"));
        report.page.add_inner_button(__("Перевірка правильності"), () => sales_report_selfcheck(report), __("Перевірка"));
    },
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (!data) return value;
        const field = column.fieldname || "";
        const tones = data.tones || {};
        if (tones[field] === "negative") {
            value = `<span style="color: #a50e0e">${value}</span>`;
        }
        if (field === "cost" && data.cost_marker) {
            const hint = frappe.utils.escape_html(__(data.cost_marker.hint));
            value = `<span title="${hint}">${data.cost_marker.mark} ${value}</span>`;
        }
        const fill = sales_report_fill(tones._level);
        if (fill) {
            value = `<div style="background: ${fill}; margin: -4px; padding: 4px;">${value}</div>`;
        }
        if (data.kind === "total") {
            value = `<b>${value}</b>`;
        }
        return value;
    },
    after_datatable_render(datatable) {
        const report = frappe.query_report;
        sales_report_header(report);

        const wrapper = $(datatable.wrapper || (report.datatable && report.datatable.wrapper));
        wrapper.off("dblclick.prd173").on("dblclick.prd173", ".dt-cell", function () {
            const row = (report.data || [])[cint($(this).attr("data-row-index"))];
            const column = report.columns && report.columns[cint($(this).attr("data-col-index")) - 1];
            if (!row || !column || !row.drill) return;
            frappe.call({
                method: `${SALES_REPORT_METHOD}.drilldown`,
                args: { row: { drill: row.drill }, column: column.fieldname, filters: report.get_filter_values() },
                callback(r) {
                    sales_report_open(report, r.message);
                },
            });
        });
    },
};

function sales_report_open(report, route) {
    if (!route) return;
    const [kind, first, second] = route;
    if (kind === "Form") {
        frappe.set_route("Form", first, second);
    } else if (kind === "List") {
        frappe.route_options = second || {};
        frappe.set_route("List", first);
    } else if (kind === "Filters") {
        // the next grouping level: the clicked group values become the report filters
        const allowed = report.filters.map((f) => f.df.fieldname);
        Object.entries(first || {}).forEach(([field, value]) => {
            if (allowed.includes(field) && value) report.set_filter_value(field, value);
        });
        report.refresh();
    }
}

function sales_report_header(report) {
    frappe.call({
        method: `${SALES_REPORT_METHOD}.get_header`,
        args: { filters: report.get_filter_values() },
        callback(r) {
            const h = r.message;
            if (!h) return;
            const lines = [h.title, ...(h.lines || [])].map((l) => frappe.utils.escape_html(l));
            report.page.main.find(".sales-report-header").remove();
            report.page.main.find(".report-wrapper").before(
                `<div class="sales-report-header" style="padding: 10px 15px; color: var(--text-muted);">${lines
                    .map((l) => `<div>${l}</div>`)
                    .join("")}</div>`
            );
        },
    });
}

function sales_report_export(report, file_type) {
    open_url_post(frappe.request.url, {
        cmd: `${SALES_REPORT_METHOD}.export_file`,
        filters: JSON.stringify(report.get_filter_values()),
        file_type: file_type,
    });
}

function sales_report_selfcheck(report) {
    frappe.call({
        method: `${SALES_REPORT_METHOD}.run_selfcheck`,
        args: { filters: report.get_filter_values() },
        callback(r) {
            const esc = frappe.utils.escape_html;
            const rows = ((r.message || {}).checks || [])
                .map((c) => {
                    const color = c.skipped ? "text-muted" : c.ok ? "text-success" : "text-danger";
                    const status = c.skipped ? __("Не застосовується") : c.ok ? __("Збігається") : __("Розбіжність");
                    return `<tr><td>${esc(c.label)}</td><td class="text-right">${c.skipped ? "" : c.left}</td><td class="text-right">${
                        c.skipped ? "" : c.right
                    }</td><td class="text-right ${color}">${c.skipped ? "" : c.diff}</td><td class="${color}">${status}</td></tr>`;
                })
                .join("");
            const d = new frappe.ui.Dialog({
                title: __("Перевірка правильності"),
                size: "large",
                fields: [{ fieldtype: "HTML", fieldname: "result" }],
            });
            d.fields_dict.result.$wrapper.html(
                `<table class="table table-bordered"><thead><tr><th>${__("Перевірка")}</th><th>${__("Ліворуч")}</th><th>${__(
                    "Праворуч"
                )}</th><th>${__("Різниця")}</th><th></th></tr></thead><tbody>${rows}</tbody></table>`
            );
            d.show();
        },
    });
}
