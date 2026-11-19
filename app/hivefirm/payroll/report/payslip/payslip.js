// ZAR-087: parameters and variants of the Payslip report; parameter behaviour is ZAR-088.
function previous_month_start() {
    const first = frappe.datetime.month_start();
    return frappe.datetime.add_months(first, -1);
}

frappe.query_reports["Payslip"] = {
    filters: [
        { fieldname: "pay_period", label: __("Pay Period"), fieldtype: "Date", reqd: 1, default: previous_month_start() },
        {
            fieldname: "organization",
            label: __("Organization"),
            fieldtype: "Link",
            options: "Organization",
            reqd: 1,
            default: frappe.defaults.get_user_default("Organization"),
        },
        { fieldname: "employee", label: __("Employee"), fieldtype: "Link", options: "Employee" },
        {
            fieldname: "department",
            label: __("Department"),
            fieldtype: "Link",
            options: "Business Unit",
            get_query: () => ({ filters: { unit_type: "department" } }),
        },
        { fieldname: "show_contributions", label: __("Show Employer Contributions"), fieldtype: "Check", default: 0 },
        {
            fieldname: "variant",
            label: __("Report Variant"),
            fieldtype: "Select",
            options: ["", "Листок співробітника", "Листки підрозділу", "Листок для співробітника (самообслуговування)"],
        },
    ],
    onload(report) {
        // no right «Бачити зарплату» → employer contributions cannot be switched on
        if (!frappe.user.has_role("Бачити зарплату") && !frappe.user.has_role("System Manager")) {
            const field = report.get_filter("show_contributions");
            if (field) field.df.hidden = 1, field.refresh();
        }
    },
};
