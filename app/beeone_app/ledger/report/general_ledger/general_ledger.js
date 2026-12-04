// BUH-241: parameters of the General Ledger (Головна книга).
const GL = "beeone_app.ledger.report.general_ledger.general_ledger.";

frappe.query_reports["General Ledger"] = {
    filters: [
        {
            fieldname: "date_from",
            label: __("Period Start"),
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.year_start(),
            on_change: () => {
                // a start after the end moves the end to the last day of the start month
                const report = frappe.query_report;
                frappe
                    .call({
                        method: "beeone_app.ledger.report.general_ledger.general_ledger_form.on_filter_change",
                        args: { filters: report.get_filter_values(), name: "date_from" },
                    })
                    .then((r) => {
                        const to = (r.message || {}).date_to;
                        if (to && to !== report.get_filter_value("date_to")) {
                            report.set_filter_value("date_to", to).then(() => report.refresh());
                        } else {
                            report.refresh();
                        }
                    });
            },
        },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        {
            fieldname: "organizations",
            label: __("Organizations"),
            fieldtype: "MultiSelectList",
            options: "Organization",
            reqd: 1,
            get_data: (text) =>
                frappe.call({ method: GL + "get_organization_choices", args: { txt: text || "" } }).then((r) => r.message || []),
        },
        {
            fieldname: "accounts",
            label: __("Accounts"),
            fieldtype: "MultiSelectList",
            options: "Ledger Account",
            get_data: (text) =>
                frappe.call({ method: GL + "get_account_choices", args: { txt: text || "" } }).then((r) => r.message || []),
        },
        { fieldname: "by_corr", label: __("Debit by Corresponding Accounts"), fieldtype: "Check", default: 1 },
        {
            fieldname: "account_level",
            label: __("Account Level"),
            fieldtype: "Select",
            options: ["Рахунок", "Субрахунок"],
            default: "Рахунок",
            reqd: 1,
        },
    ],
};
