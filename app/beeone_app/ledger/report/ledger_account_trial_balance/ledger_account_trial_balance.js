// BUH-013: parameters of the ledger account trial balance.
// BUH-143: a change of the account rebuilds grouping, subconto filters, quantity and currency.
// BUH-147: report variants, drill-down to the card / journal / object, red opposite balance.
const OSVA_REPORT = "beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance";
const OSVA_RED = "color: red";
const OSVA_VARIANTS = ["За субконто", "Розрахунки за контрагентами", "Запаси за складами", "Запаси за партіями", "З кореспонденцією"];
const OSVA_FORM = "beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance_form";

frappe.query_reports["Ledger Account Trial Balance"] = {
    formatter(value, row, column, data, default_formatter) {
        let text = default_formatter(value, row, column, data);
        if (!data) return text;
        const name = column.fieldname;
        const esc = frappe.utils.escape_html;
        if (name === "group_value" && data.drill_account) {
            text = `<a href="#" class="osva-drill-card" data-row="${esc(JSON.stringify({
                account: data.drill_account, subconto: data.drill_subconto || {}, currency: data.drill_currency || null,
            }))}">${text}</a>`;
        } else if (name === "group_value" && data.object_kind) {
            text = `<a href="#" class="osva-drill-object" data-kind="${esc(data.object_kind)}" data-value="${esc(data.object_value)}">${text}</a>`;
        } else if ((name === "turnover_dr" || name === "turnover_cr") && data.corr_code) {
            text = `<a href="#" class="osva-drill-corr" data-account="${esc(data.drill_account)}" data-corr="${esc(data.corr_code)}" data-side="${name.slice(-2)}">${text}</a>`;
        }
        const side = name.endsWith("_dr") ? "dr" : name.endsWith("_cr") ? "cr" : null;
        const staged = name.startsWith("opening") || name.startsWith("closing");
        if (staged && side && data.red_side === side && value) return `<span style="${OSVA_RED}">${text}</span>`;
        return text;
    },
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
                    method: "beeone_app.ledger.report.ledger_account_trial_balance.ledger_account_trial_balance.get_organization_choices",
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
        { fieldname: "subconto_filters", label: __("Subconto Filters"), fieldtype: "Data", hidden: 1 },
        { fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency" },
        { fieldname: "with_amount", label: __("With Amount"), fieldtype: "Check", default: 1 },
        { fieldname: "with_quantity", label: __("With Quantity"), fieldtype: "Check", default: 0 },
        { fieldname: "by_corr", label: __("By Correspondence"), fieldtype: "Check", default: 0 },
        {
            fieldname: "variant",
            label: __("Report Variant"),
            fieldtype: "Select",
            options: OSVA_VARIANTS,
            default: OSVA_VARIANTS[0],
        },
    ],
    // a double click on a row: the card, the analysis and the turnover of the account with the subconto of the row
    drill_menu(report, row) {
        if (!row || !row.menu_account) return null;
        return frappe
            .call({
                method: `${OSVA_REPORT}.drill_menu`,
                args: {
                    filters: report.get_values(),
                    account: row.menu_account,
                    subconto: row.menu_subconto || {},
                    currency: row.menu_currency || null,
                },
            })
            .then((r) =>
                (r.message || []).map((item) => ({
                    icon: "file-text",
                    label: item.label,
                    run: () => {
                        frappe.route_options = item.filters;
                        frappe.set_route("query-report", item.report);
                    },
                }))
            );
    },
    onload(report) {
        const main = $(report.page.main);
        main.on("click", "a.osva-drill-card", function (e) {
            e.preventDefault();
            const row = JSON.parse($(this).attr("data-row"));
            frappe
                .call({
                    method: `${OSVA_REPORT}.drill_card`,
                    args: {
                        filters: report.get_values(),
                        drill_account: row.account,
                        drill_subconto: row.subconto,
                        drill_currency: row.currency,
                    },
                })
                .then((r) => {
                    if (!r.message) return;
                    frappe.route_options = r.message;
                    frappe.set_route("query-report", "Ledger Account Card");
                });
        });
        main.on("click", "a.osva-drill-object", function (e) {
            e.preventDefault();
            frappe
                .call({ method: `${OSVA_REPORT}.drill_object`, args: { kind: $(this).data("kind"), value: $(this).data("value") } })
                .then((r) => r.message && frappe.set_route("Form", r.message.doctype, r.message.name));
        });
        main.on("click", "a.osva-drill-corr", function (e) {
            e.preventDefault();
            frappe
                .call({
                    method: `${OSVA_REPORT}.drill_corr`,
                    args: {
                        filters: report.get_values(),
                        account: $(this).data("account"),
                        corr_account: $(this).data("corr"),
                        side: $(this).data("side"),
                    },
                })
                .then((r) => {
                    if (!r.message) return;
                    frappe.route_options = r.message;
                    frappe.set_route("query-report", "Ledger Journal");
                });
        });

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
                    ["levels", "subconto_filters", "with_quantity", "currency", "with_amount"].forEach((name) => {
                        if (report.get_filter(name)) report.set_filter_value(name, res[name]);
                    });
                });
        };
    },
};
