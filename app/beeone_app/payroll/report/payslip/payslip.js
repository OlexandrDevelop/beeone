// ZAR-087/088: parameters, variants and parameter behaviour of the Payslip report.
const PAYSLIP = "beeone_app.payroll.report.payslip.payslip";

function previous_month_start() {
    const first = frappe.datetime.month_start();
    return frappe.datetime.add_months(first, -1);
}

let syncing = false;

// ask the server for the consistent state: month to its first day, a foreign employee cleared,
// the self-service role forced to its own employee without employer contributions
function sync_params() {
    const report = frappe.query_report;
    if (syncing || !report) return;
    syncing = true;
    frappe
        .xcall(PAYSLIP + ".params_state", { filters: report.get_filter_values() })
        .then((state) => {
            report.set_filter_value({
                pay_period: state.pay_period,
                employee: state.employee || "",
                department: state.department || "",
                show_contributions: state.show_contributions,
            });
            const employee = report.get_filter("employee");
            if (employee) {
                employee.df.read_only = state.employee_locked ? 1 : 0;
                employee.df.reqd = state.employee_locked ? 1 : 0;
                employee.refresh();
            }
            const contributions = report.get_filter("show_contributions");
            if (contributions) {
                contributions.df.hidden = state.show_contributions_enabled ? 0 : 1;
                contributions.refresh();
            }
        })
        .finally(() => (syncing = false));
}

frappe.query_reports["Payslip"] = {
    filters: [
        { fieldname: "pay_period", label: __("Pay Period"), fieldtype: "Date", reqd: 1, default: previous_month_start(), on_change: () => sync_params() },
        {
            fieldname: "organization",
            label: __("Organization"),
            fieldtype: "Link",
            options: "Organization",
            reqd: 1,
            default: frappe.defaults.get_user_default("Organization"),
            on_change: () => {
                // a new organization drops the employee and the department
                const report = frappe.query_report;
                report.set_filter_value({ employee: "", department: "" });
                sync_params();
            },
        },
        {
            fieldname: "employee",
            label: __("Employee"),
            fieldtype: "Link",
            options: "Employee",
            // only employees of the organization with records for the month (and in the department)
            get_query: () => {
                const f = frappe.query_report.get_filter_values();
                return {
                    query: PAYSLIP + ".employee_query",
                    filters: { organization: f.organization, pay_period: f.pay_period, department: f.department },
                };
            },
            on_change: () => sync_params(),
        },
        {
            fieldname: "department",
            label: __("Department"),
            fieldtype: "Link",
            options: "Business Unit",
            get_query: () => ({ filters: { unit_type: "department" } }),
            on_change: () => sync_params(),
        },
        { fieldname: "show_contributions", label: __("Show Employer Contributions"), fieldtype: "Check", default: 0 },
        {
            fieldname: "variant",
            label: __("Report Variant"),
            fieldtype: "Select",
            options: ["", "Листок співробітника", "Листки підрозділу", "Листок для співробітника (самообслуговування)"],
        },
    ],
    // ZAR-090: negative debt (overpayment) red, section rows bold
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (!data) return value;
        if ((data.tones || {})[column.fieldname] === "negative") value = `<span style="color: #a50e0e">${value}</span>`;
        if (data.bold) value = `<b>${value}</b>`;
        return value;
    },
    // double click on a sum opens the documents that formed it
    after_datatable_render(datatable) {
        const report = frappe.query_report;
        const wrapper = $(datatable.wrapper || (report.datatable && report.datatable.wrapper));
        wrapper.off("dblclick.zar090").on("dblclick.zar090", ".dt-cell", function () {
            const row = (report.data || [])[cint($(this).attr("data-row-index"))];
            const column = report.columns && report.columns[cint($(this).attr("data-col-index")) - 1];
            if (!row || !column || !row.drill) return;
            frappe.call({
                method: PAYSLIP + ".drilldown",
                args: { row: { drill: row.drill }, column: column.fieldname, filters: report.get_filter_values() },
                callback(r) {
                    if (!r.message) return;
                    const [kind, first, second] = r.message;
                    if (kind === "Form") frappe.set_route("Form", first, second);
                    else {
                        frappe.route_options = second || {};
                        frappe.set_route("List", first);
                    }
                },
            });
        });
    },
    onload(report) {
        // print on A5 / A4 and PDF in Ukrainian
        for (const size of ["A5", "A4"]) {
            report.page.add_inner_button(__("PDF {0}", [size]), () => {
                const args = { filters: JSON.stringify(report.get_filter_values()), page_size: size };
                open_url_post(frappe.request.url + "?cmd=" + PAYSLIP + ".export_pdf", args);
            }, __("Print"));
        }
        report.page.add_inner_button(__("Print"), () => {
            frappe.xcall(PAYSLIP + ".print_html", { filters: report.get_filter_values() }).then((html) => {
                const w = window.open("");
                w.document.write(html);
                w.document.close();
                w.print();
            });
        }, __("Print"));
        // no right «Бачити зарплату» → employer contributions cannot be switched on;
        // the self-service role gets its own employee, locked
        sync_params();
    },
};
