// T-2596: «Розрахунки з ПФУ за лікарняними» (docs/зарплата/звіт-розрахунки-з-пфу.md) — accrued, received and the debt of
// the Pension Fund; the debt at the end is the balance of 377 of the fund.
frappe.query_reports["PFU Sick Leave Settlements"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
        { fieldname: "date_from", label: __("Date From"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
        { fieldname: "date_to", label: __("Date To"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
    ],
};
