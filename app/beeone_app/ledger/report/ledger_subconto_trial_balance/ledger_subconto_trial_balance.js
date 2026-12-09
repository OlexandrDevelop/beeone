// BUH-245: parameters of the ledger subconto trial balance.
const LSTB = "beeone_app.ledger.report.ledger_subconto_trial_balance.ledger_subconto_trial_balance";
const LSTB_FORM = "beeone_app.ledger.report.ledger_subconto_trial_balance.ledger_subconto_trial_balance_form";

function lstb_changed(report, name) {
    frappe
        .call({ method: `${LSTB_FORM}.on_filter_change`, args: { filters: report.get_values(), name } })
        .then((r) => {
            const res = r.message || {};
            const values = {};
            if (name === "date_from" && res.date_to) values.date_to = res.date_to;
            if (name === "levels") {
                values.accounts = res.accounts || [];
                if ((res.removed_accounts || []).length) {
                    frappe.show_alert({
                        message: __("Accounts without the chosen subconto kinds were removed: {0}", [
                            res.removed_accounts.join(", "),
                        ]),
                        indicator: "orange",
                    });
                }
            }
            if (Object.keys(values).length) report.set_filter_value(values);
        });
}

frappe.query_reports["Ledger Subconto Trial Balance"] = {
    filters: [
        { fieldname: "date_from", label: __("Period Start"), fieldtype: "Date", reqd: 1,
            default: frappe.datetime.month_start(), on_change: () => lstb_changed(frappe.query_report, "date_from") },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        {
            fieldname: "organizations",
            label: __("Organizations"),
            fieldtype: "MultiSelectList",
            options: "Organization",
            reqd: 1,
            get_data: (text) =>
                frappe
                    .call({ method: `${LSTB}.get_organization_choices`, args: { txt: text || "" } })
                    .then((r) => r.message || []),
        },
        {
            fieldname: "levels",
            label: __("Subconto Kinds"),
            fieldtype: "MultiSelectList",
            options: "Subconto Kind",
            reqd: 1,
            get_data: (text) => frappe.db.get_link_options("Subconto Kind", text),
            on_change: () => {
                const levels = frappe.query_report.get_filter_value("levels") || [];
                if (levels.length < 1 || levels.length > 3) {
                    frappe.show_alert({ message: __("Specify from 1 to 3 subconto kinds"), indicator: "red" });
                    return;
                }
                lstb_changed(frappe.query_report, "levels");
            },
        },
        {
            fieldname: "accounts",
            label: __("Accounts"),
            fieldtype: "MultiSelectList",
            options: "Ledger Account",
            get_data: (text) =>
                frappe
                    .call({
                        method: `${LSTB}.get_account_choices`,
                        args: { levels: frappe.query_report.get_filter_value("levels"), txt: text || "" },
                    })
                    .then((r) => r.message || []),
        },
        { fieldname: "subconto_filters", label: __("Subconto Filters"), fieldtype: "Code", options: "JSON" },
        { fieldname: "with_accounts", label: __("With Accounts"), fieldtype: "Check", default: 0 },
        { fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
        { fieldname: "with_amount", label: __("With Amount"), fieldtype: "Check", default: 1 },
        { fieldname: "with_quantity", label: __("With Quantity"), fieldtype: "Check", default: 0 },
    ],
};
