// GRO-317: negatives in red, bold activity subtotals, header, Excel/PDF export and the correctness check of the
// Cash Flow Report. Filter behaviour is GRO-314, variants and drill-down GRO-316.
const CASH_FLOW_REPORT_METHOD = "hivefirm.money.report.cash_flow_report.cash_flow_report";
const CASH_FLOW_REPORT_TONE_STEPS = 8;

function cash_flow_report_fill(step) {
    if (!step) return null;
    const channel = Math.floor(255 - (55 * step) / CASH_FLOW_REPORT_TONE_STEPS + 0.5);
    return `rgb(${channel}, ${channel}, ${channel})`;
}

const cash_flow_report_prev = frappe.query_reports["Cash Flow Report"] || {};

frappe.query_reports["Cash Flow Report"] = Object.assign({}, cash_flow_report_prev, {
    onload(report) {
        if (cash_flow_report_prev.onload) cash_flow_report_prev.onload(report);
        report.page.add_inner_button(__("Excel"), () => cash_flow_report_export(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => cash_flow_report_export(report, "pdf"), __("Export"));
        report.page.add_inner_button(__("Перевірка правильності"), () => cash_flow_report_selfcheck(report), __("Перевірка"));
        const account_filter = report.get_filter("cash_account");
        if (account_filter) {
            account_filter.df.get_options = () => {
                const kind = report.get_filter_value("cash_kind");
                return kind === "bank" ? "Bank Account" : (kind === "cash" ? "Cash Box" : "");
            };
        }
        const kind_filter = report.get_filter("cash_kind");
        if (kind_filter) {
            const old_change = kind_filter.df.on_change;
            kind_filter.df.on_change = () => {
                if (old_change) old_change();
                const af = report.get_filter("cash_account");
                if (af) {
                    if (af.get_value()) af.set_value("");
                    af.refresh();
                }
            };
        }
    },
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (!data) return value;
        const tones = data.tones || {};
        if (tones[column.fieldname || ""] === "negative") {
            value = `<span style="color: #a50e0e">${value}</span>`;
        }
        const fill = cash_flow_report_fill(tones._level);
        if (fill) {
            value = `<div style="background: ${fill}; margin: -4px; padding: 4px;">${value}</div>`;
        }
        if (data.bold) {
            value = `<b>${value}</b>`;
        }
        return value;
    },
    after_datatable_render(datatable) {
        if (cash_flow_report_prev.after_datatable_render) cash_flow_report_prev.after_datatable_render(datatable);
        cash_flow_report_header(frappe.query_report);
    },
});

function cash_flow_report_header(report) {
    frappe.call({
        method: `${CASH_FLOW_REPORT_METHOD}.get_header`,
        args: { filters: report.get_filter_values() },
        callback(r) {
            const h = r.message;
            if (!h) return;
            const lines = [h.title, ...(h.lines || [])].map((l) => frappe.utils.escape_html(l));
            report.page.main.find(".cash-flow-report-header").remove();
            report.page.main.find(".report-wrapper").before(
                `<div class="cash-flow-report-header" style="padding: 10px 15px; color: var(--text-muted);">${lines
                    .map((l) => `<div>${l}</div>`)
                    .join("")}</div>`
            );
        },
    });
}

function cash_flow_report_export(report, file_type) {
    open_url_post(frappe.request.url, {
        cmd: `${CASH_FLOW_REPORT_METHOD}.export_file`,
        filters: JSON.stringify(report.get_filter_values()),
        file_type: file_type,
    });
}

function cash_flow_report_selfcheck(report) {
    frappe.call({
        method: `${CASH_FLOW_REPORT_METHOD}.run_selfcheck`,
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
