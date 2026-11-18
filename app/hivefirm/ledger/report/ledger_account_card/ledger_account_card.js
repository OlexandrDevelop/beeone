// BUH-011: filters are registered in report metadata; defaults are set on load.
frappe.query_reports["Ledger Account Card"] = {
    onload(report) {
        const today = frappe.datetime.get_today();
        report.set_filter_value("date_from", frappe.datetime.month_start(today));
        report.set_filter_value("date_to", frappe.datetime.month_end(today));
        report.set_filter_value("side", "both");
        report.set_filter_value("limit", 5000);
    },
};
