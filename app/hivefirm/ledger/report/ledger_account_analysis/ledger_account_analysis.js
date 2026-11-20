// BUH-236: parameters of the ledger account analysis; a change of the account adjusts subconto filters and currency.
const ACAN_FORM = "hivefirm.ledger.report.ledger_account_analysis.ledger_account_analysis_form";
const ACAN_REPORT = "hivefirm.ledger.report.ledger_account_analysis.ledger_account_analysis";

frappe.query_reports["Ledger Account Analysis"] = {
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
                frappe
                    .call({ method: `${ACAN_REPORT}.get_organization_choices`, args: { txt: text || "" } })
                    .then((r) => r.message || []),
        },
        { fieldname: "account", label: __("Account"), fieldtype: "Link", options: "Ledger Account", reqd: 1 },
        { fieldname: "subconto_filters", label: __("Subconto Filters"), fieldtype: "Code", options: "JSON" },
        { fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
        {
            fieldname: "corr_level",
            label: __("Correspondent Accounts Down To"),
            fieldtype: "Select",
            options: ["Рахунок", "Субрахунок"],
            default: "Субрахунок",
            reqd: 1,
        },
        {
            fieldname: "period_step",
            label: __("Expand By Periods"),
            fieldtype: "Select",
            options: ["Немає", "Місяць", "Квартал"],
            default: "Немає",
            reqd: 1,
        },
    ],
    onload(report) {
        const account = report.get_filter("account");
        if (!account) return;
        account.df.onchange = () => {
            frappe
                .call({
                    method: `${ACAN_FORM}.account_changed`,
                    args: { filters: report.get_values(), account: account.get_value() || null },
                })
                .then((r) => {
                    const res = r.message || {};
                    ["subconto_filters", "currency"].forEach((name) => {
                        if (report.get_filter(name)) report.set_filter_value(name, res[name]);
                    });
                });
        };
    },
};
