// GRO-353: Bank Journal — day totals bold, Excel/PDF export, document opens its form.
const BJ = "beeone_app.money.report.bank_journal.bank_journal.";

frappe.query_reports["Bank Journal"] = {
    onload(report) {
        report.page.add_inner_button(__("Excel"), () => export_file(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => export_file(report, "pdf"), __("Export"));
    },
    formatter(value, row, column, data, default_formatter) {
        let html = default_formatter(value, row, column, data);
        if (data && data.bold) html = `<b>${html}</b>`;
        return html;
    },
};

function export_file(report, file_type) {
    open_url_post(frappe.request.url, { cmd: BJ + "export_file", filters: JSON.stringify(report.get_values()), file_type });
}
