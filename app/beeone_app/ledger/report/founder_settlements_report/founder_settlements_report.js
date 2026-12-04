// BUH-255: parameters and drill-down of the founder settlements report.
const FOUNDER_ACCOUNTS = { unpaid_capital: "46", opening: "671", accrued: "671", taxes: "671", paid: "671", closing: "671" };

frappe.query_reports["Founder Settlements Report"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
        { fieldname: "date_from", label: __("Period Start"), fieldtype: "Date", reqd: 1, default: frappe.datetime.year_start() },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today() },
        { fieldname: "founder", label: __("Founder"), fieldtype: "Link", options: "Counterparty" },
    ],
    onload(report) {
        if (report.get_filter_value("organization")) return;
        frappe
            .call({ method: "beeone_app.ledger.report.founder_settlements_report.founder_settlements_report.get_default_organization" })
            .then((r) => r.message && report.set_filter_value("organization", r.message));
    },
    // The amount opens the subconto card «Контрагенти» = founder on the account 46 / 671 (672 is on the card of 67).
    formatter(value, row, column, data, default_formatter) {
        const html = default_formatter(value, row, column, data);
        const account = FOUNDER_ACCOUNTS[column.fieldname];
        if (!account || !data || !data.founder || data.is_total) return html;
        const filters = frappe.query_report.get_filter_values();
        return `<a href="#" data-account="${account}" data-founder="${frappe.utils.escape_html(data.founder)}"
            onclick="frappe.query_reports['Founder Settlements Report'].drill(this); return false;">${html}</a>`;
    },
    drill(el) {
        const filters = frappe.query_report.get_filter_values();
        frappe.route_options = {
            organization: filters.organization,
            account: el.dataset.account,
            date_from: filters.date_from,
            date_to: filters.date_to,
            subconto_filters: JSON.stringify({ counterparty: el.dataset.founder }),
        };
        frappe.set_route("query-report", "Ledger Account Card");
    },
};
