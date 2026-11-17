// KNT-054: filters are registered in report metadata.
frappe.query_reports["Counterparty Dossier"] = {
    onload(report) {
        const today = frappe.datetime.get_today();
        report.set_filter_value("date_from", frappe.datetime.year_start());
        report.set_filter_value("date_to", today);
        report.set_filter_value("currency_mode", "accounting");
    },
};
