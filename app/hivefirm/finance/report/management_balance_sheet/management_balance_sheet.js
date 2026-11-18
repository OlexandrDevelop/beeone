// FIN-003: filters and variants of the management balance sheet.
frappe.query_reports["Management Balance Sheet"] = {
    filters: [
        { fieldname: "as_of_date", label: __("As of Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization" },
        { fieldname: "compare_date", label: __("Compare with Date"), fieldtype: "Date" },
        {
            fieldname: "amount_in",
            label: __("Show in"),
            fieldtype: "Select",
            options: "Валюта обліку\nВалюта розрахунків",
            default: "Валюта обліку",
            reqd: 1,
        },
        {
            fieldname: "expand_by",
            label: __("Expand by"),
            fieldtype: "Select",
            options: "Рахунки\nСубконто",
            default: "Рахунки",
            reqd: 1,
        },
        { fieldname: "include_current_result", label: __("Include Current Result"), fieldtype: "Check", default: 1 },
    ],
    onload(report) {
        const compare = report.get_filter("compare_date");
        const as_of = report.get_filter("as_of_date");
        const check = () => {
            const as_of_value = report.get_filter_value("as_of_date");
            const compare_value = report.get_filter_value("compare_date");
            if (as_of_value && as_of_value > frappe.datetime.get_today()) {
                frappe.msgprint(__("Дата балансу не може бути в майбутньому"));
                report.set_filter_value("as_of_date", frappe.datetime.get_today());
            } else if (compare_value && as_of_value && compare_value >= as_of_value) {
                frappe.msgprint(__("Дата порівняння має бути раніше за дату балансу"));
                report.set_filter_value("compare_date", "");
            }
        };
        [compare, as_of].forEach((f) => f && f.df && (f.df.onchange = check));
    },
};
