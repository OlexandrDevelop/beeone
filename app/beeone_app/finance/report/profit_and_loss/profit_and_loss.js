// FIN-006: filters are registered in report metadata; defaults depend on today's date.
// FIN-367: formatting (loss in red, totals bold), header, Excel/PDF export, double-click drilldown, reconciliation.
const PNL_AMOUNT_FIELDS = ["amount", "total", "gross_profit", "net_result"];
const PNL_METHOD = "beeone_app.finance.report.profit_and_loss";

function pnl_is_amount_column(fieldname) {
    return PNL_AMOUNT_FIELDS.includes(fieldname) || (fieldname || "").startsWith("period_");
}

frappe.query_reports["Profit And Loss"] = {
    onload(report) {
        const business_line = report.get_filter("business_line");
        if (business_line) {
            business_line.df.get_query = () => {
                let filters = {};
                frappe.call({
                    method: "beeone_app.finance.choice.business_line_query",
                    args: { filters: report.get_values() },
                    async: false,
                    callback: (r) => (filters = r.message || {}),
                });
                return { filters };
            };
        }
        report.set_filter_value("period_from", frappe.datetime.month_start());
        report.set_filter_value("period_to", frappe.datetime.month_end());

        report.page.add_inner_button(__("Excel"), () => pnl_export(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => pnl_export(report, "pdf"), __("Export"));
        report.page.add_inner_button(__("Звірка"), () => pnl_reconcile(report), __("Перевірка"));
    },
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        const field = column.fieldname || "";
        if (data && (pnl_is_amount_column(field) || field.startsWith("net_")) && flt(data[field]) < 0) {
            value = `<span style="color: red">${value}</span>`;
        }
        if (data && (data.bold || data.is_total)) {
            value = `<b>${value}</b>`;
        }
        return value;
    },
    after_datatable_render(datatable) {
        const report = frappe.query_report;
        pnl_header(report);

        const wrapper = $(datatable.wrapper || (report.datatable && report.datatable.wrapper));
        wrapper.off("dblclick.fin367").on("dblclick.fin367", ".dt-cell", function () {
            const row = (report.data || [])[cint($(this).attr("data-row-index"))];
            const column = report.columns && report.columns[cint($(this).attr("data-col-index")) - 1];
            if (!row || !column) return;
            frappe.call({
                method: `${PNL_METHOD}.drilldown.drilldown`,
                args: { row_key: row, column: column.fieldname, filters: report.get_filter_values() },
                callback(r) {
                    const res = r.message;
                    if (!res) return;
                    if (res.kind === "document") {
                        frappe.set_route("Form", res.doctype, res.name);
                    } else if (res.kind === "report") {
                        frappe.route_options = res.filters;
                        frappe.set_route("query-report", res.report);
                    } else {
                        pnl_documents_dialog(res.rows || [], res.title || __("Розшифровка"));
                    }
                },
            });
        });
    },
};

function pnl_header(report) {
    frappe.call({
        method: `${PNL_METHOD}.drilldown.get_header`,
        args: { filters: report.get_filter_values() },
        callback(r) {
            const h = r.message;
            if (!h) return;
            const lines = (h.lines || [h]).map((l) => frappe.utils.escape_html(l));
            report.page.main.find(".pnl-header").remove();
            report.page.main.find(".report-wrapper").before(
                `<div class="pnl-header" style="padding: 10px 15px; color: var(--text-muted);">${lines
                    .map((l) => `<div>${l}</div>`)
                    .join("")}</div>`
            );
        },
    });
}

function pnl_documents_dialog(rows, title) {
    const esc = frappe.utils.escape_html;
    const d = new frappe.ui.Dialog({
        title: `${__("Розшифровка")}: ${esc(title)}`,
        size: "extra-large",
        fields: [{ fieldtype: "HTML", fieldname: "table" }],
    });
    const headers = [__("Дата"), __("Документ"), __("Стаття"), __("Напрям діяльності"), __("Сума")];
    const body = rows.length
        ? rows
              .map((r) => {
                  const doc =
                      r.registrar_type && r.registrar
                          ? `<a data-doctype="${esc(r.registrar_type)}" data-name="${esc(r.registrar)}">${esc(r.document)}</a>`
                          : esc(r.document || "");
                  const amount = format_currency(r.amount || 0);
                  return `<tr><td>${esc(r.date || "")}</td><td>${doc}</td><td>${esc(r.item || "")}</td><td>${esc(
                      r.business_line || ""
                  )}</td><td class="text-right">${flt(r.amount) < 0 ? `<span style="color: red">${amount}</span>` : amount}</td></tr>`;
              })
              .join("")
        : `<tr><td colspan="${headers.length}" class="text-center text-muted">${__("Немає записів")}</td></tr>`;
    d.fields_dict.table.$wrapper.html(
        `<table class="table table-bordered"><thead><tr>${headers
            .map((h) => `<th>${h}</th>`)
            .join("")}</tr></thead><tbody>${body}</tbody></table>`
    );
    d.fields_dict.table.$wrapper.on("click", "a[data-name]", function (e) {
        e.preventDefault();
        frappe.set_route("Form", $(this).data("doctype"), $(this).data("name"));
    });
    d.show();
}

function pnl_reconcile(report) {
    frappe.call({
        method: `${PNL_METHOD}.reconcile.reconcile`,
        args: { filters: report.get_filter_values() },
        callback(r) {
            const res = r.message || {};
            const rows = (res.checks || [])
                .map((c) => {
                    const status = c.skipped ? __("Не застосовується") : c.ok ? __("Збігається") : __("Розбіжність");
                    const color = c.skipped ? "text-muted" : c.ok ? "text-success" : "text-danger";
                    return `<tr><td>${frappe.utils.escape_html(c.label)}</td><td class="text-right">${
                        c.skipped ? "" : format_currency(c.left)
                    }</td><td class="text-right">${c.skipped ? "" : format_currency(c.right)}</td><td class="text-right ${color}">${
                        c.skipped ? "" : format_currency(c.diff)
                    }</td><td class="${color}">${status}</td></tr>`;
                })
                .join("");
            const d = new frappe.ui.Dialog({
                title: __("Перевірка правильності"),
                size: "large",
                fields: [{ fieldtype: "HTML", fieldname: "result" }],
            });
            d.fields_dict.result.$wrapper.html(
                `<table class="table table-bordered"><thead><tr><th>${__("Перевірка")}</th><th>${__("Звіт")}</th><th>${__(
                    "Джерело"
                )}</th><th>${__("Різниця")}</th><th></th></tr></thead><tbody>${rows}</tbody></table>`
            );
            d.show();
        },
    });
}

function pnl_export(report, file_type) {
    open_url_post(frappe.request.url, {
        cmd: `${PNL_METHOD}.drilldown.export_file`,
        filters: JSON.stringify(report.get_filter_values()),
        file_type: file_type,
    });
}
