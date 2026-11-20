// BUH-238: parameters of the ledger account turnover report.
const TURNOVER_REPORT = "hivefirm.ledger.report.ledger_account_turnover.ledger_account_turnover";
const TURNOVER_FORM = "hivefirm.ledger.report.ledger_account_turnover.ledger_account_turnover_form";
const TURNOVER_STEPS = ["День", "Тиждень", "Місяць", "Квартал", "Рік"];

frappe.query_reports["Ledger Account Turnover"] = {
    filters: [
        {
            fieldname: "date_from",
            label: __("Period Start"),
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.year_start(),
        },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        {
            fieldname: "organizations",
            label: __("Organizations"),
            fieldtype: "MultiSelectList",
            options: "Organization",
            reqd: 1,
            get_data: (text) =>
                frappe
                    .call({ method: `${TURNOVER_REPORT}.get_organization_choices`, args: { txt: text || "" } })
                    .then((r) => r.message || []),
        },
        { fieldname: "account", label: __("Account"), fieldtype: "Link", options: "Ledger Account", reqd: 1 },
        {
            fieldname: "period_step",
            label: __("Period Step"),
            fieldtype: "Select",
            options: TURNOVER_STEPS,
            default: "Місяць",
            reqd: 1,
        },
        { fieldname: "subconto_filters", label: __("Subconto Filters"), fieldtype: "Code", options: "JSON" },
        { fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
        { fieldname: "by_corr", label: __("By Correspondence"), fieldtype: "Check", default: 0 },
    ],
    onload(report) {
        const date_from = report.get_filter("date_from");
        if (!date_from) return;
        date_from.df.onchange = () => {
            frappe
                .call({ method: `${TURNOVER_FORM}.on_filter_change`, args: { filters: report.get_values(), name: "date_from" } })
                .then((r) => {
                    const res = r.message || {};
                    if (res.date_to) report.set_filter_value("date_to", res.date_to);
                });
        };
    },
};
