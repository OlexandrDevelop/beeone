// T-2560: «Залишки відпусток» (docs/зарплата/залишки-відпусток.md) — the annual vacation days on a date.
frappe.query_reports["Vacation Balance"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
        { fieldname: "date", label: __("Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
        { fieldname: "department", label: __("Department"), fieldtype: "Link", options: "Business Unit" },
        { fieldname: "employee", label: __("Employee"), fieldtype: "Link", options: "Employee" },
        { fieldname: "working_only", label: __("Working Only"), fieldtype: "Check", default: 1 },
    ],
};
