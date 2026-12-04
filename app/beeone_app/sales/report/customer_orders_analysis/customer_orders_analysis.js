// Copyright (c) 2026, HiveFirm contributors
// License: MIT. See LICENSE

frappe.query_reports["Customer Orders Analysis"] = {
    onload(report) {
        // the period of a report by default: from the first day of the current month to today (PRD-14-1)
        if (!report.get_filter_value("date_from")) report.set_filter_value("date_from", frappe.datetime.month_start());
        if (!report.get_filter_value("date_to")) report.set_filter_value("date_to", frappe.datetime.get_today());
    },
};
