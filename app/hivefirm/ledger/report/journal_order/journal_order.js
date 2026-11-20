// BUH-243: parameters of the journal-order report; the calculation is BUH-244.
const JO = "hivefirm.ledger.report.journal_order.";

frappe.query_reports["Journal Order"] = {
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
                frappe.call({ method: JO + "journal_order.get_organization_choices", args: { txt: text || "" } }).then((r) => r.message || []),
        },
        { fieldname: "account", label: __("Account"), fieldtype: "Link", options: "Ledger Account", reqd: 1 },
        { fieldname: "subconto_filters", label: __("Subconto Filters"), fieldtype: "Code", options: "JSON" },
        { fieldname: "by_subconto", label: __("By Subconto"), fieldtype: "Check", default: 0 },
        { fieldname: "by_day", label: __("Expand By Days"), fieldtype: "Check", default: 0 },
    ],
    onload(report) {
        const account = report.get_filter("account");
        if (!account || !account.df) return;
        account.df.onchange = () =>
            frappe
                .call({ method: JO + "journal_order_form.account_changed", args: { filters: report.get_values(), account: account.get_value() } })
                .then((r) => {
                    const m = r.message || {};
                    report.set_filter_value("subconto_filters", JSON.stringify(m.subconto_filters || []));
                    report.set_filter_value("by_subconto", m.by_subconto || 0);
                });
    },
};
