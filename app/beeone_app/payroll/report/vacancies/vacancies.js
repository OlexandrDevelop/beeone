// T-2595: «Вакансії» (docs/зарплата/звіт-вакансії.md) — the vacant staff units on a date.
frappe.query_reports["Vacancies"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
        { fieldname: "date", label: __("Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
        { fieldname: "department", label: __("Department"), fieldtype: "Link", options: "Business Unit" },
        { fieldname: "vacant_only", label: __("Vacant Only"), fieldtype: "Check", default: 1 },
    ],
};
