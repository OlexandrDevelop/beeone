// BUH-011: filters are registered in report metadata; defaults are set on load.
// BUH-134: a change of the account adjusts the subconto filters, quantity and currency.
const CARD_FORM = "hivefirm.ledger.report.ledger_account_card.ledger_account_card_form";

frappe.query_reports["Ledger Account Card"] = {
    onload(report) {
        const today = frappe.datetime.get_today();
        report.set_filter_value("date_from", frappe.datetime.month_start(today));
        report.set_filter_value("date_to", frappe.datetime.month_end(today));
        report.set_filter_value("side", "both");
        report.set_filter_value("limit", 5000);

        const account = report.get_filter("account");
        if (!account) return;
        account.df.onchange = () => {
            const value = account.get_value();
            frappe
                .call({
                    method: `${CARD_FORM}.account_changed`,
                    args: { filters: report.get_values(), account: value || null },
                })
                .then((r) => {
                    const res = r.message || {};
                    // the correspondent account is left as is
                    ["subconto_filters", "with_quantity", "currency"].forEach((name) => {
                        if (report.get_filter(name)) report.set_filter_value(name, res[name]);
                    });
                });
        };
    },
};
