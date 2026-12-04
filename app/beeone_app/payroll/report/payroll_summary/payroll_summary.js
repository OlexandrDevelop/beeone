// ZAR-091: filters are registered in report metadata; defaults are set on load.
// ZAR-092: the parameters narrow one another (class → kinds, organization → department/employee, production order).
const PS = "beeone_app.payroll.report.payroll_summary.payroll_summary.";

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

        report.page.add_inner_button(__("Excel"), () => payroll_summary_export(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => payroll_summary_export(report, "pdf"), __("Export"));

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
    // ZAR-095: negative figures red, plan deviation over 10 % yellow and over 20 % red, group and grand totals bold
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (!data) return value;
        const tone = (data.tones || {})[column.fieldname];
        if (tone === "negative") value = `<span style="color: #a50e0e">${value}</span>`;
        else if (tone === "yellow") value = `<div style="background: #fff3b0; margin: -4px; padding: 4px;">${value}</div>`;
        else if (tone === "red") value = `<div style="background: #a50e0e; color: #fff; margin: -4px; padding: 4px;">${value}</div>`;
        if (data.bold) value = `<b>${value}</b>`;
        return value;
    },
    after_datatable_render(datatable) {
        const report = frappe.query_report;
        payroll_summary_header(report);
        const wrapper = $(datatable.wrapper || (report.datatable && report.datatable.wrapper));
        wrapper.off("dblclick.zar095").on("dblclick.zar095", ".dt-cell", function () {
            const row = (report.data || [])[cint($(this).attr("data-row-index"))];
            const column = report.columns && report.columns[cint($(this).attr("data-col-index")) - 1];
            if (!row || !column || !row.drill) return;
            frappe.call({
                method: PS + "drilldown",
                args: { row: { drill: row.drill }, column: column.fieldname, filters: report.get_filter_values() },
                callback(r) {
                    payroll_summary_open(r.message);
                },
            });
        });
    },
};

function payroll_summary_open(route) {
    if (!route) return;
    const [kind, first, second] = route;
    frappe.route_options = second || {};
    frappe.set_route(kind === "Report" ? "query-report" : kind, first);
}

function payroll_summary_header(report) {
    frappe.call({
        method: PS + "get_header",
        args: { filters: report.get_filter_values() },
        callback(r) {
            const h = r.message;
            if (!h) return;
            const lines = [h.title, ...(h.lines || [])].map((l) => frappe.utils.escape_html(l));
            report.page.main.find(".payroll-summary-header").remove();
            report.page.main.find(".report-wrapper").before(
                `<div class="payroll-summary-header" style="padding: 10px 15px; color: var(--text-muted);">${lines
                    .map((l) => `<div>${l}</div>`)
                    .join("")}</div>`
            );
        },
    });
}

function payroll_summary_export(report, file_type) {
    open_url_post(frappe.request.url, {
        cmd: PS + "export_file",
        filters: JSON.stringify(report.get_filter_values()),
        file_type: file_type,
    });
}
