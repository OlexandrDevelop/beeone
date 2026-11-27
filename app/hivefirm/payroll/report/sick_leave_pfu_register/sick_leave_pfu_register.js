// T-2576: «Реєстр заяв-розрахунків ПФУ» (docs/зарплата/лікарняний.md, «Заява-розрахунок ПФУ») — the posted sick leaves
// by the date of the start, their days and amounts of the Pension Fund and the state of the claim.
frappe.query_reports["Sick Leave PFU Register"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
        { fieldname: "date_from", label: __("Date From"), fieldtype: "Date", default: frappe.datetime.month_start() },
        { fieldname: "date_to", label: __("Date To"), fieldtype: "Date", default: frappe.datetime.month_end() },
        {
            fieldname: "pfu_status",
            label: __("PFU Claim Status"),
            fieldtype: "Select",
            options: ["", "not_needed", "to_file", "filed", "paid", "refused"].map((value) => ({ value, label: value ? __(value, null, "Sick Leave") : "" })),
        },
    ],
};
