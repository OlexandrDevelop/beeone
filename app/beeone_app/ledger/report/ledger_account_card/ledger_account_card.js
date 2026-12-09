// BUH-011: filters are registered in report metadata; defaults are set on load.
// BUH-134: a change of the account adjusts the subconto filters, quantity and currency.
// BUH-137: variant filter, drill-down to the document and to the card of the correspondent account, red marks.
const CARD_FORM = "beeone_app.ledger.report.ledger_account_card.ledger_account_card_form";

const CARD_FORM_REPORT = "beeone_app.ledger.report.ledger_account_card.ledger_account_card";
const RED = "color: red";
const AMOUNT_RED = { debit: "red_debit", credit: "red_credit" };
const CORR_COLUMNS = ["corr_account", "account_dr", "account_cr"];

frappe.query_reports["Ledger Account Card"] = {
    formatter(value, row, column, data, default_formatter) {
        let text = default_formatter(value, row, column, data);
        if (!data) return text;
        const name = column.fieldname;
        if (name === "registrar" && data.registrar_type && data.registrar_name) {
            text = `<a href="#" class="card-drill-registrar" data-doctype="${frappe.utils.escape_html(
                data.registrar_type
            )}" data-name="${frappe.utils.escape_html(data.registrar_name)}">${text}</a>`;
        } else if (CORR_COLUMNS.includes(name) && value && (name === "corr_account" || value === data.corr_account)) {
            // the correspondent account under «Дебет» / «Кредит» opens its card
            text = `<a href="#" class="card-drill-corr" data-account="${frappe.utils.escape_html(value)}">${text}</a>`;
        }
        const red = (name === "running_balance" && data.red_balance) || (AMOUNT_RED[name] && data[AMOUNT_RED[name]]);
        return red ? `<span style="${RED}">${text}</span>` : text;
    },
    onload(report) {
        // the defaults only where empty: a drill-down from another report has already set its period
        const today = frappe.datetime.get_today();
        const empty = (name) => !report.get_filter_value(name);
        if (empty("date_from")) report.set_filter_value("date_from", frappe.datetime.month_start(today));
        if (empty("date_to")) report.set_filter_value("date_to", frappe.datetime.month_end(today));
        if (empty("side")) report.set_filter_value("side", "both");
        if (empty("limit")) report.set_filter_value("limit", 5000);

        if (!report.get_filter("variant")) {
            const field = report.page.add_field({
                fieldname: "variant",
                label: __("Report Variant"),
                fieldtype: "Select",
                options: [
                    { value: "card", label: __("card") },
                    { value: "daily", label: __("daily") },
                ],
                default: "card",
                change: () => report.refresh(),
            });
            report.filters.push(field);
            report.set_filter_value("variant", "card");
        }

        $(report.page.main).on("click", "a.card-drill-registrar", function (e) {
            e.preventDefault();
            frappe
                .call({
                    method: `${CARD_FORM_REPORT}.drill_registrar`,
                    args: { registrar_type: $(this).data("doctype"), registrar: $(this).data("name") },
                })
                .then((r) => r.message && frappe.set_route("Form", r.message.doctype, r.message.name));
        });
        $(report.page.main).on("click", "a.card-drill-corr", function (e) {
            e.preventDefault();
            frappe
                .call({
                    method: `${CARD_FORM_REPORT}.drill_corr_account`,
                    args: { filters: report.get_values(), corr_account: $(this).data("account") },
                })
                .then((r) => {
                    if (!r.message) return;
                    frappe.route_options = r.message;
                    frappe.set_route("query-report", "Ledger Account Card");
                    frappe.query_report && frappe.query_report.refresh();
                });
        });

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
                    ["subconto_filters", "with_quantity", "currency", "with_amount"].forEach((name) => {
                        if (report.get_filter(name)) report.set_filter_value(name, res[name]);
                    });
                });
        };
    },
};
