// GRO-313: layout (negative closing in red, totals bold), header, Excel/PDF export (the files are landscape).
const CBR = "beeone_app.money.report.cash_balance_report.cash_balance_report.";

frappe.query_reports["Cash Balance Report"] = {
    formatter(value, row, column, data, default_formatter) {
        let html = default_formatter(value, row, column, data);
        if (!data) return html;
        if (data.bold) html = `<b>${html}</b>`;
        if ((data.red || []).includes(column.fieldname)) {
            html = `<span style="color: red">${html}</span>`;
        }
        return html;
    },
    after_datatable_render() {
        const report = frappe.query_report;
        frappe.call({ method: CBR + "get_header", args: { filters: report.get_values() } }).then((r) => {
            const h = r.message || {};
            report.page.set_title(h.title || __("Cash Balance Report"));
            report.page.set_title_sub(h.text || "");
        });
    },
    onload(report) {
        report.page.add_inner_button(__("Excel"), () => export_file(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => export_file(report, "pdf"), __("Export"));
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
};

function export_file(report, file_type) {
    open_url_post(frappe.request.url, { cmd: CBR + "export_file", filters: JSON.stringify(report.get_values()), file_type });
}
