// ADM-005: filters are registered in report metadata.
frappe.query_reports["Activity Log Report"] = {
    onload(report) {
        report.set_filter_value("period_from", frappe.datetime.get_today() + " 00:00:00");
        report.set_filter_value("period_to", frappe.datetime.now_datetime());
    },
};
