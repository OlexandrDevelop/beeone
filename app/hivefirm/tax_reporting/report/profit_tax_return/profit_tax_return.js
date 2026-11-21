frappe.query_reports["Profit Tax Return"] = {
    async onload(report) {
        const today = frappe.datetime.get_today();
        const defaults = {};
        if (!report.get_filter_value("year")) defaults.year = Number(today.slice(0, 4));
        if (!report.get_filter_value("period_number")) {
            defaults.period_number = Math.ceil(Number(today.slice(5, 7)) / 3);
        }
        if (Object.keys(defaults).length) await report.set_filter_value(defaults);
    },
};
