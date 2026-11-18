// BUH-014: filters of the financial statement F1 «Баланс».
const quarter_ends = ["03-31", "06-30", "09-30", "12-31"];

function last_completed_quarter_end() {
    const today = frappe.datetime.get_today();
    const year = parseInt(today.slice(0, 4));
    const candidates = quarter_ends.map((md) => `${year}-${md}`).reverse();
    return candidates.find((d) => d < today) || `${year - 1}-12-31`;
}

frappe.query_reports["Balance Sheet F1"] = {
    filters: [
        {
            fieldname: "organization",
            label: __("Organization"),
            fieldtype: "Link",
            options: "Organization",
            reqd: 1,
            default: frappe.defaults.get_user_default("Organization"),
        },
        { fieldname: "report_date", label: __("Report Date"), fieldtype: "Date", reqd: 1, default: last_completed_quarter_end() },
        {
            fieldname: "statement_form",
            label: __("Statement Form"),
            fieldtype: "Select",
            options: "full\nsmall\nmicro",
            reqd: 1,
        },
        { fieldname: "unit", label: __("Unit"), fieldtype: "Select", options: "тис. грн\nгрн", default: "тис. грн", reqd: 1 },
    ],
    onload(report) {
        const date_filter = report.get_filter("report_date");
        if (date_filter && date_filter.df) {
            date_filter.df.onchange = () => {
                const value = report.get_filter_value("report_date");
                if (value && !quarter_ends.includes(value.slice(5))) {
                    frappe.msgprint(__("Звітна дата має бути кінцем кварталу"));
                    report.set_filter_value("report_date", last_completed_quarter_end());
                }
            };
        }
    },
};
