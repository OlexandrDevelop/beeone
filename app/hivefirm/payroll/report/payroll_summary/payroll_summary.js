// ZAR-091: filters are registered in report metadata; defaults are set on load.
// ZAR-092: the parameters narrow one another (class → kinds, organization → department/employee, production order).
const PS = "hivefirm.payroll.report.payroll_summary.payroll_summary.";

frappe.query_reports["Payroll Summary"] = {
    onload(report) {
        const classes = () => (report.get_filter_value("earning_class") || "").toString();
        const kind = report.get_filter("earning_kind");
        if (kind) {
            kind.get_query = () => ({ query: PS + "earning_kind_query", filters: { earning_class: classes() } });
        }
        const department = report.get_filter("department");
        if (department) department.get_query = () => ({ filters: { unit_type: "department", is_group: 0 } });
        const employee = report.get_filter("employee");
        if (employee) {
            employee.get_query = () => {
                const organization = report.get_filter_value("organization");
                return { filters: organization ? { organization } : {} };
            };
        }
        // production_order is visible only with the use_production option
        frappe.call({ method: PS + "params_state", args: { filters: report.get_filter_values(true) } }).then((r) => {
            const hidden = r.message && r.message.production_order.hidden;
            const field = report.get_filter("production_order");
            if (field) field.df.hidden = hidden ? 1 : 0;
            if (field) field.refresh();
        });
        // a narrower class drops the kinds outside it
        const class_field = report.get_filter("earning_class");
        if (class_field) {
            const previous = class_field.df.onchange;
            class_field.df.onchange = () => {
                if (previous) previous();
                const chosen = classes().split(",").filter(Boolean);
                const kinds = report.get_filter_value("earning_kind") || [];
                if (!kinds.length || !chosen.length) return;
                frappe
                    .call({
                        method: "frappe.client.get_list",
                        args: { doctype: "Earning Deduction Kind", filters: { name: ["in", kinds], earning_class: ["in", chosen] }, pluck: "name", limit_page_length: 0 },
                    })
                    .then((r) => report.set_filter_value("earning_kind", (r.message || []).map((row) => row.name || row)));
            };
        }
        // a change of the organization clears the department and the employee
        const organization = report.get_filter("organization");
        if (organization) {
            const previous = organization.df.onchange;
            organization.df.onchange = () => {
                if (previous) previous();
                report.set_filter_value({ department: "", employee: "" });
            };
        }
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
