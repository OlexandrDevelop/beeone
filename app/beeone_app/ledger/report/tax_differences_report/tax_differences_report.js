// BUH-252: parameters of the tax differences report; the amounts are calculated by the next tasks.
const TD = "beeone_app.ledger.report.tax_differences_report.tax_differences_report.";

function refresh_apply(report) {
    const organization = report.get_filter_value("organization");
    const date_to = report.get_filter_value("date_to");
    if (!organization || !date_to) return;
    frappe.call({ method: TD + "default_apply_differences", args: { organization, date_to } }).then((r) => {
        report.set_filter_value("apply_differences", r.message ? 1 : 0);
    });
}

frappe.query_reports["Tax Differences Report"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1, on_change: refresh_apply },
        { fieldname: "date_from", label: __("Period Start"), fieldtype: "Date", reqd: 1, default: frappe.datetime.year_start() },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, on_change: refresh_apply },
        { fieldname: "apply_differences", label: __("Apply Differences"), fieldtype: "Check" },
        {
            fieldname: "variant",
            label: __("Report Variant"),
            fieldtype: "Select",
            options: "Податкові різниці\nАмортизація за активами",
            default: "Податкові різниці",
        },
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        return data && data.bold ? `<b>${value}</b>` : value;
    },
};
