// GRO-347: filter defaults and the lender -> loan dependency.
const LOANS_REPORT_METHOD = "beeone_app.money.report.loans_report.loans_report";
const LOANS_REPORT_OPEN_ONLY = { "Кредити і позики": 1, "Короткострокові / довгострокові": 0, "Відсотки за період": 0 };

frappe.query_reports["Loans Report"] = {
    filters: [
        {
            fieldname: "variant",
            label: __("Variant"),
            fieldtype: "Select",
            options: ["Кредити і позики", "Короткострокові / довгострокові", "Відсотки за період"],
            default: "Кредити і позики",
            on_change() {
                const report = frappe.query_report;
                report.set_filter_value("open_only", LOANS_REPORT_OPEN_ONLY[report.get_filter_value("variant")] ?? 1);
                report.refresh();
            },
        },
        {
            fieldname: "organization",
            label: __("Organization"),
            fieldtype: "Link",
            options: "Organization",
            reqd: 1,
            default: frappe.boot.beeone_default_organization || undefined,
        },
        {
            fieldname: "date_from",
            label: __("Period From"),
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.year_start(),
        },
        {
            fieldname: "date_to",
            label: __("Period To"),
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.get_today(),
        },
        {
            fieldname: "lender",
            label: __("Lender"),
            fieldtype: "Link",
            options: "Counterparty",
            on_change() {
                const report = frappe.query_report;
                const lender = report.get_filter_value("lender");
                const loan = report.get_filter_value("loan");
                if (!loan || !lender) return report.refresh();
                frappe.db.get_value("Loan", loan, "lender").then((r) => {
                    if (!r.message || r.message.lender !== lender) report.set_filter_value("loan", "");
                    report.refresh();
                });
            },
        },
        {
            fieldname: "loan",
            label: __("Loan"),
            fieldtype: "Link",
            options: "Loan",
            get_query() {
                const report = frappe.query_report;
                const filters = { deletion_mark: 0 };
                for (const key of ["organization", "lender", "loan_kind"]) {
                    const value = report.get_filter_value(key);
                    if (value) filters[key] = value;
                }
                return { filters };
            },
        },
        {
            fieldname: "loan_kind",
            label: __("Loan Kind"),
            fieldtype: "Select",
            options: ["", "bank_credit", "loan", "repayable_aid"].map((v) => ({ value: v, label: v ? __(frappe.model.unscrub(v)) : "" })),
        },
        {
            fieldname: "open_only",
            label: __("Open Only"),
            fieldtype: "Check",
            default: 1,
        },
    ],
    onload(report) {
        report.page.add_inner_button(__("Excel"), () => loans_report_export(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => loans_report_export(report, "pdf"), __("Export"));
    },
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (!data) return value;
        const tones = data.tones || {};
        if (tones._row === "overdue" || tones[column.fieldname || ""] === "negative") {
            value = `<span style="color: #a50e0e">${value}</span>`;
        }
        if (data.bold) value = `<b>${value}</b>`;
        return value;
    },
    after_datatable_render() {
        loans_report_header(frappe.query_report);
        loans_report_drilldown(frappe.query_report);
    },
};

function loans_report_header(report) {
    frappe.call({
        method: `${LOANS_REPORT_METHOD}.get_header`,
        args: { filters: report.get_filter_values() },
        callback(r) {
            const h = r.message;
            if (!h) return;
            const lines = [h.title, ...(h.lines || [])].map((l) => frappe.utils.escape_html(l));
            report.page.main.find(".loans-report-header").remove();
            report.page.main.find(".report-wrapper").before(
                `<div class="loans-report-header" style="padding: 10px 15px; color: var(--text-muted);">${lines
                    .map((l) => `<div>${l}</div>`)
                    .join("")}</div>`
            );
        },
    });
}

// double click: the loan card on the label, the registrar documents on an amount
function loans_report_drilldown(report) {
    const wrapper = report.page.main.find(".report-wrapper");
    wrapper.off("dblclick.loans_report").on("dblclick.loans_report", ".dt-cell", function () {
        const cell = report.datatable && report.datatable.cellmanager.getCell(
            $(this).data("col-index"), $(this).data("row-index"));
        if (!cell) return;
        const data = report.data[cell.rowIndex];
        const column = report.columns[cell.colIndex - 1];
        if (!data || !column) return;
        const key = { loan: data.loan, lender: data.lender, term_kind: data.term_kind };
        frappe.call({
            method: `${LOANS_REPORT_METHOD}.get_drilldown`,
            args: { row_key: key, column: column.fieldname, filters: report.get_filter_values() },
            callback(r) {
                const res = r.message;
                if (!res) return;
                if (!Array.isArray(res)) return frappe.set_route("Form", res.doctype, res.name);
                if (!res.length) return frappe.msgprint(__("Немає документів"));
                const d = new frappe.ui.Dialog({ title: __("Документи"), size: "large" });
                const esc = frappe.utils.escape_html;
                d.$body.html(`<table class="table table-bordered"><tbody>${res
                    .map((x) => `<tr><td>${frappe.datetime.str_to_user(x.date)}</td><td><a href="/app/${frappe.router.slug(x.document_type)}/${encodeURIComponent(x.document)}">${esc(__(x.document_type))} ${esc(x.document)}</a></td><td class="text-right">${format_currency(x.amount)}</td></tr>`)
                    .join("")}</tbody></table>`);
                d.show();
            },
        });
    });
}

function loans_report_export(report, file_type) {
    open_url_post(frappe.request.url, {
        cmd: `${LOANS_REPORT_METHOD}.export_file`,
        filters: JSON.stringify(report.get_filter_values()),
        file_type: file_type,
    });
}
