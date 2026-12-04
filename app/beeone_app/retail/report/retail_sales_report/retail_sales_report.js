// ROZ-010: parameters of the Retail Sales Report; the display behavior belongs to ROZ-190...
frappe.query_reports["Retail Sales Report"] = {
    filters: [
        {
            fieldname: "organization",
            label: __("Organization"),
            fieldtype: "Link",
            options: "Organization",
            reqd: 1,
            default: frappe.defaults.get_user_default("organization"),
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
        {
            fieldname: "store",
            label: __("Store"),
            fieldtype: "Link",
            options: "Business Unit",
            get_query: () => ({ filters: { unit_type: "retail_store" } }),
        },
        { fieldname: "pos_register", label: __("POS Register"), fieldtype: "Link", options: "POS Register" },
        { fieldname: "cashier", label: __("Cashier"), fieldtype: "Link", options: "User" },
        { fieldname: "shift", label: __("Shift"), fieldtype: "Link", options: "POS Shift" },
        {
            fieldname: "payment_kind",
            label: __("Payment Kind"),
            fieldtype: "Select",
            options: ["", "cash", "card"],
        },
        { fieldname: "item", label: __("Item"), fieldtype: "Link", options: "Item" },
        { fieldname: "show_returns", label: __("Show Returns"), fieldtype: "Check", default: 1 },
    ],
};
