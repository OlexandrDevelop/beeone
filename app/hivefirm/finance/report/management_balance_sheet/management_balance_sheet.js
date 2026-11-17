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
};
