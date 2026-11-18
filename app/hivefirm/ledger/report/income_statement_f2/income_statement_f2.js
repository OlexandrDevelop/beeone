// BUH-015: parameters of «Income Statement F2»; the form follows Ledger Policy on the reporting date.
function last_quarter_end() {
    const today = frappe.datetime.str_to_obj(frappe.datetime.get_today());
    const quarter_start = new Date(today.getFullYear(), Math.floor(today.getMonth() / 3) * 3, 1);
    return frappe.datetime.add_days(frappe.datetime.obj_to_str(quarter_start), -1);
}

frappe.query_reports["Income Statement F2"] = {
    onload(report) {
        if (!report.get_filter_value("report_date")) {
            report.set_filter_value("report_date", last_quarter_end());
        }
        const refresh_form = () => {
            const organization = report.get_filter_value("organization");
            const report_date = report.get_filter_value("report_date");
            if (!organization || !report_date) {
                return;
            }
            frappe.call({
                method: "hivefirm.ledger.report.income_statement_f2.income_statement_f2.default_statement_form",
                args: { organization, report_date },
                callback: (r) => r.message && report.set_filter_value("statement_form", r.message),
            });
        };
        report.get_filter("organization").df.onchange = refresh_form;
        report.get_filter("report_date").df.onchange = refresh_form;
    },
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (data && data.bold) {
            value = `<b>${value}</b>`;
        }
        return value;
    },
};
