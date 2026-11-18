// BUH-013: parameters of the ledger account trial balance.
// BUH-143: a change of the account rebuilds grouping, subconto filters, quantity and currency.
const OSVA_FORM = "hivefirm.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance_form";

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
            get_data: (text) =>
                frappe
                    .call({
                        method: `${OSVA_FORM}.get_level_choices`,
                        args: { account: frappe.query_report && frappe.query_report.get_filter_value("account"), txt: text || "" },
                    })
                    .then((r) => r.message || []),
        },
        { fieldname: "subconto_filters", label: __("Subconto Filters"), fieldtype: "Code", options: "JSON" },
        { fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
        { fieldname: "with_quantity", label: __("With Quantity"), fieldtype: "Check", default: 0 },
        { fieldname: "by_corr", label: __("By Correspondence"), fieldtype: "Check", default: 0 },
    ],
    onload(report) {
        const account = report.get_filter("account");
        if (!account) return;
        account.df.onchange = () => {
            frappe
                .call({
                    method: `${OSVA_FORM}.account_changed`,
                    args: { filters: report.get_values(), account: account.get_value() || null },
                })
                .then((r) => {
                    const res = r.message || {};
                    ["levels", "subconto_filters", "with_quantity", "currency"].forEach((name) => {
                        if (report.get_filter(name)) report.set_filter_value(name, res[name]);
                    });
                });
        };
    },
};
