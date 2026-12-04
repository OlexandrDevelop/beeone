// FIN-004: filters are registered in report metadata; defaults are the current quarter.
// FIN-320: the organization choice offers only organizations with the cash method on period_to.
// FIN-325: formatting (loss in red, totals bold), header, Excel/PDF export, double-click drilldown, reconciliation.

frappe.query_reports["Income Expense Cash Report"] = {
    onload_post_render(report) {
        const field = report.get_filter("organization");
        if (!field) return;
        const refresh = () =>
            frappe
                .call({
                    method: "beeone_app.finance.report.income_expense_cash_report.income_expense_cash_report.organization_query",
                    args: { filters: report.get_values() },
                })
                .then((r) => {
                    field.df.get_query = () => ({ filters: r.message || {} });
                });
        refresh();
        const period_to = report.get_filter("period_to");
        if (period_to) period_to.df.onchange = refresh;
    },
    onload(report) {
        const today = frappe.datetime.get_today();
        const first = frappe.datetime.quarter_start
            ? frappe.datetime.quarter_start(today)
            : frappe.datetime.month_start(today);
        report.set_filter_value("period_from", first);
        report.set_filter_value("period_to", frappe.datetime.add_days(frappe.datetime.add_months(first, 3), -1));

        report.page.add_inner_button(__("Excel"), () => export_file(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => export_file(report, "pdf"), __("Export"));
        report.page.add_inner_button(
            __("Звірка з рухом коштів"),
            () => show_reconcile_dialog(report),
            __("Перевірка")
        );
    },
    formatter(value, row, column, data, default_formatter) {
        let text = default_formatter(value, row, column, data);
        if (!data) return text;

        const isAmountCol =
            ["income", "expense", "result", "total", "ytd"].includes(column.fieldname) ||
            (column.fieldname && (column.fieldname.startsWith("period_") || column.fieldname.startsWith("ytd_")));

        const isLoss =
            (isAmountCol && flt(value) < 0) ||
            (data.type === "result" && flt(value) < 0) ||
            (data.negative_columns && data.negative_columns.includes(column.fieldname));

        if (isLoss) {
            text = `<span style="color: red">${text}</span>`;
        }

        if (data.bold || data.is_total || data.is_group_row || data.is_group) {
            text = `<b>${text}</b>`;
        }

        return text;
    },
    after_datatable_render(datatable) {
        const report = frappe.query_report;
        show_header(report);

        const wrapper = $(datatable.wrapper || (report.datatable && report.datatable.wrapper));
        wrapper.off("dblclick.fin325").on("dblclick.fin325", ".dt-cell", function () {
            const rowIndex = cint($(this).attr("data-row-index"));
            const colIndex = cint($(this).attr("data-col-index"));
            const data = report.data || [];
            const row = data[rowIndex];
            if (!row) return;

            const column = report.columns && report.columns[colIndex - 1];
            const fieldname = column ? column.fieldname : "row_label";

            frappe.call({
                method: "beeone_app.finance.report.income_expense_cash_report.drilldown.drilldown",
                args: {
                    row_key: row,
                    column: fieldname,
                    filters: report.get_filter_values(),
                },
                callback(r) {
                    const res = r.message;
                    if (!res) return;

                    if (res.kind === "document" && res.doctype && res.name) {
                        frappe.set_route("Form", res.doctype, res.name);
                        return;
                    }

                    const rows = Array.isArray(res) ? res : res.rows || res.documents || [];
                    show_documents_dialog(rows, row.row_label || row.item || __("Розшифровка"));
                },
            });
        });
    },
};

function show_header(report) {
    frappe.call({
        method: "beeone_app.finance.report.income_expense_cash_report.drilldown.get_header",
        args: { filters: report.get_filter_values() },
        callback(r) {
            const h = r.message;
            if (!h) return;
            const subtitle = typeof h === "string" ? h : [h.period, h.organization, h.note].filter(Boolean).join(" · ");
            report.page.set_title_sub(subtitle);

            report.page.main.find(".cash-report-header").remove();
            report.page.main.find(".report-wrapper").before(
                `<div class="cash-report-header" style="padding: 10px 15px; font-weight: 500; font-size: 13px; color: var(--text-muted); background: var(--fg-color, #fff); border-bottom: 1px solid var(--border-color, #d1d8dd); margin-bottom: 10px;">
                    <div>${subtitle}</div>
                </div>`
            );
        },
    });
}

function show_documents_dialog(rows, title) {
    const esc = frappe.utils.escape_html;
    const d = new frappe.ui.Dialog({
        title: `${__("Документи оплати")}: ${esc(title)}`,
        size: "extra-large",
        fields: [{ fieldtype: "HTML", fieldname: "table" }],
    });

    const headers = [
        __("Дата"),
        __("Документ"),
        __("Контрагент"),
        __("Стаття"),
        __("Сума"),
    ];

    const bodyRows = rows.map((r) => [
        esc(r.date || r.posting_date || ""),
        r.payment_document_type && r.payment_document
            ? `<a data-doctype="${esc(r.payment_document_type)}" data-name="${esc(r.payment_document)}">${esc(r.document || `${r.payment_document_type} ${r.payment_document}`)}</a>`
            : esc(r.document || ""),
        esc(r.counterparty || ""),
        esc(r.item || r.income_expense_item || ""),
        format_currency(r.amount != null ? r.amount : r.сума || 0),
    ]);

    const tableHtml = `
        <table class="table table-bordered table-hover">
            <thead>
                <tr>${headers.map((h) => `<th>${h}</th>`).join("")}</tr>
            </thead>
            <tbody>
                ${
                    bodyRows.length
                        ? bodyRows.map((cols) => `<tr>${cols.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")
                        : `<tr><td colspan="${headers.length}" class="text-center text-muted">${__("Немає записів")}</td></tr>`
                }
            </tbody>
        </table>
    `;

    d.fields_dict.table.$wrapper.html(tableHtml);
    d.fields_dict.table.$wrapper.on("click", "a[data-name]", function (e) {
        e.preventDefault();
        const doctype = $(this).data("doctype");
        const name = $(this).data("name");
        if (doctype && name) {
            frappe.set_route("Form", doctype, name);
        }
    });
    d.show();
}

function show_reconcile_dialog(report) {
    const filters = report.get_filter_values();
    frappe.call({
        method: "beeone_app.finance.report.income_expense_cash_report.reconcile.reconcile",
        args: {
            period_from: filters.period_from,
            period_to: filters.period_to,
            organization: filters.organization,
        },
        callback(r) {
            const res = r.message || {};
            const equal = res.diff === 0;
            const statusClass = equal ? "text-success" : "text-danger";
            const statusText = equal ? __("Звірено без розбіжностей") : __("Є розбіжність");

            const content = `
                <div style="font-size: 14px; line-height: 1.8;">
                    <div style="margin-bottom: 15px; font-weight: bold;" class="${statusClass}">
                        ${statusText}
                    </div>
                    <table class="table table-bordered">
                        <tr>
                            <td><b>${__("Доходи за звітом (касовий метод)")}</b></td>
                            <td class="text-right">${format_currency(res.income_report || 0)}</td>
                        </tr>
                        <tr>
                            <td><b>${__("Платежі покупців за рухом грошових коштів (без ПДВ)")}</b></td>
                            <td class="text-right">${format_currency(res.income_cash_flow || 0)}</td>
                        </tr>
                        <tr>
                            <td><b>${__("Розбіжність (diff)")}</b></td>
                            <td class="text-right font-weight-bold ${statusClass}">
                                ${format_currency(res.diff || 0)}
                            </td>
                        </tr>
                    </table>
                </div>
            `;

            const d = new frappe.ui.Dialog({
                title: __("Звірка з рухом грошових коштів"),
                fields: [{ fieldtype: "HTML", fieldname: "result" }],
            });
            d.fields_dict.result.$wrapper.html(content);
            d.show();
        },
    });
}

function export_file(report, file_type) {
    const filters = JSON.stringify(report.get_values());
    open_url_post(frappe.request.url, {
        cmd: "beeone_app.finance.report.income_expense_cash_report.drilldown.export_file",
        filters: filters,
        file_type: file_type,
    });
}
