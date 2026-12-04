// BUH-160: on_filter_change refills statement_form from Ledger Policy.
// BUH-015: parameters of «Income Statement F2»; the form follows Ledger Policy on the reporting date.
function last_quarter_end() {
    const today = frappe.datetime.str_to_obj(frappe.datetime.get_today());
    const quarter_start = new Date(today.getFullYear(), Math.floor(today.getMonth() / 3) * 3, 1);
    return frappe.datetime.add_days(frappe.datetime.obj_to_str(quarter_start), -1);
}

const form_method = "beeone_app.ledger.report.income_statement_f2.income_statement_f2_form.";

function apply_policy_form(name) {
    const report = frappe.query_report;
    return frappe
        .call({ method: form_method + "on_filter_change", args: { filters: report.get_filter_values(), name } })
        .then((r) => {
            const form = (r.message || {}).statement_form;
            if (form && form !== report.get_filter_value("statement_form")) {
                return report.set_filter_value("statement_form", form);
            }
        })
        .then(() => report.refresh());
}

frappe.query_reports["Income Statement F2"] = {
    onload(report) {
        if (!report.get_filter_value("report_date")) {
            report.set_filter_value("report_date", last_quarter_end());
        }
        report.get_filter("organization").df.onchange = () => apply_policy_form("organization");
        report.get_filter("report_date").df.onchange = () => apply_policy_form("report_date");
    },
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (data && data.bold) {
            value = `<b>${value}</b>`;
        }
        return value;
    },
};
