frappe.query_reports["Earnings Deductions Analysis"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
        { fieldname: "date_from", label: __("From Date"), fieldtype: "Date", default: frappe.datetime.month_start(), reqd: 1 },
        { fieldname: "date_to", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today(), reqd: 1 },
        { fieldname: "employee", label: __("Employee"), fieldtype: "Link", options: "Employee" },
        { fieldname: "details", label: __("Document Details"), fieldtype: "Check" },
    ],
    formatter(value, row, column, data, default_formatter) {
        if (column.fieldname === "record_kind") value = __(value);
        if (data && data.is_total && column.fieldname === "employee") value = __("Разом");
        return '<span style="font-weight:400">' + default_formatter(value, row, column, data) + '</span>';
    },
};
