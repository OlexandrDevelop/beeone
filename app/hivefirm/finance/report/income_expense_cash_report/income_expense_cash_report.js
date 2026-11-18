// FIN-004: filters are registered in report metadata; defaults are the current quarter.
// FIN-320: the organization choice offers only organizations with the cash method on period_to.
frappe.query_reports["Income Expense Cash Report"] = {
    onload_post_render(report) {
        const field = report.get_filter("organization");
        if (!field) return;
        const refresh = () =>
            frappe
                .call({
                    method: "hivefirm.finance.report.income_expense_cash_report.income_expense_cash_report.organization_query",
                    args: { filters: report.get_values() },
                })
                .then((r) => {
                    field.df.get_query = () => ({ filters: r.message || {} });
                });
        refresh();
        const period_to = report.get_filter("period_to");
        if (period_to) period_to.df.onchange = refresh;
    },
    onload(report) {
        const today = frappe.datetime.get_today();
        const first = frappe.datetime.quarter_start
            ? frappe.datetime.quarter_start(today)
            : frappe.datetime.month_start(today);
        report.set_filter_value("period_from", first);
        report.set_filter_value("period_to", frappe.datetime.add_days(frappe.datetime.add_months(first, 3), -1));
    },
};
