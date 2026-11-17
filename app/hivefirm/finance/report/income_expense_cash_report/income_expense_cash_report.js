// FIN-004: filters are registered in report metadata; defaults are the current quarter.
frappe.query_reports["Income Expense Cash Report"] = {
    onload(report) {
        const today = frappe.datetime.get_today();
        const first = frappe.datetime.quarter_start
            ? frappe.datetime.quarter_start(today)
            : frappe.datetime.month_start(today);
        report.set_filter_value("period_from", first);
        report.set_filter_value("period_to", frappe.datetime.add_days(frappe.datetime.add_months(first, 3), -1));
    },
};
