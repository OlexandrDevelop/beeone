// ZAR-091: filters are registered in report metadata; defaults are set on load.
frappe.query_reports["Payroll Summary"] = {
    onload(report) {
        const today = frappe.datetime.get_today();
        const month_start = frappe.datetime.month_start(today);
        const year_start = frappe.datetime.year_start(today);
        // the current year up to the end of the previous month (January: the month itself)
        const end = month_start === year_start ? frappe.datetime.month_end(today) : frappe.datetime.add_days(month_start, -1);
        report.set_filter_value("period", [year_start, end]);
        report.set_filter_value("earning_class", "accrual,deduction,employer_contribution");

        if (!report.get_filter("variant")) {
            const field = report.page.add_field({
                fieldname: "variant",
                label: __("Report Variant"),
                fieldtype: "Select",
                options: [
                    { value: "Фонд оплати праці по підрозділах", label: __("Фонд оплати праці по підрозділах") },
                    { value: "Зведення по співробітниках", label: __("Зведення по співробітниках") },
                    { value: "Податки з зарплати", label: __("Податки з зарплати") },
                    { value: "План-факт фонду оплати праці", label: __("План-факт фонду оплати праці") },
                ],
                default: "Фонд оплати праці по підрозділах",
                change: () => report.refresh(),
            });
            report.filters.push(field);
            report.set_filter_value("variant", "Фонд оплати праці по підрозділах");
        }
    },
};
