// GRO-354: Advance Holders Report — parameters, variants, overdue amounts in red.
frappe.query_reports["Advance Holders Report"] = {
    filters: [
        {
            fieldname: "organization",
            label: __("Organization"),
            fieldtype: "Link",
            options: "Organization",
            reqd: 1,
            default: frappe.boot.hivefirm_default_organization || undefined,
        },
        {
            fieldname: "date_from",
            label: __("Period From"),
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.month_start(),
        },
        {
            fieldname: "date_to",
            label: __("Period To"),
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.get_today(),
        },
        { fieldname: "employee", label: __("Advance Holder"), fieldtype: "Link", options: "Employee" },
        { fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
        { fieldname: "by_document", label: __("By Documents"), fieldtype: "Check", default: 0 },
        {
            fieldname: "variant",
            label: __("Variant"),
            fieldtype: "Select",
            options: ["", "Розрахунки з підзвітними", "Прострочені звіти"],
            default: "Розрахунки з підзвітними",
        },
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (data && data.days_overdue > 0 && ["days_overdue", "closing"].includes(column.fieldname)) {
            value = `<span style="color: var(--red-500, red)">${value}</span>`;
        }
        return value;
    },
};
