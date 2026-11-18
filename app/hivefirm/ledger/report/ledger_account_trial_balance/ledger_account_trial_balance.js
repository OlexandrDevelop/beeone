// BUH-013: parameters of the ledger account trial balance.
frappe.query_reports["Ledger Account Trial Balance"] = {
    filters: [
        { fieldname: "date_from", label: __("Period Start"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        {
            fieldname: "organizations",
            label: __("Organizations"),
            fieldtype: "MultiSelectList",
            options: "Organization",
            reqd: 1,
            get_data: (text) =>
                frappe.call({
                    method: "hivefirm.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance.get_organization_choices",
                    args: { txt: text || "" },
                }).then((r) => r.message || []),
        },
        { fieldname: "account", label: __("Account"), fieldtype: "Link", options: "Ledger Account", reqd: 1 },
        {
            fieldname: "levels",
            label: __("Grouping"),
            fieldtype: "MultiSelectList",
            options: "Subconto Kind",
            get_data: (text) => frappe.db.get_link_options("Subconto Kind", text),
        },
        { fieldname: "subconto_filters", label: __("Subconto Filters"), fieldtype: "Code", options: "JSON" },
        { fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
        { fieldname: "with_quantity", label: __("With Quantity"), fieldtype: "Check", default: 0 },
        { fieldname: "by_corr", label: __("By Correspondence"), fieldtype: "Check", default: 0 },
    ],
};
