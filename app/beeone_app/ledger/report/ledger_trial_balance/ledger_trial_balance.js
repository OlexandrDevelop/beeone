// BUH-012: parameters of the ledger trial balance.
// BUH-142: variants, drill-down, header, red marks, Excel/PDF export (the print dialog is landscape A4).
const LTB = "beeone_app.ledger.report.ledger_trial_balance.ledger_trial_balance.";
// the quantity opens the same menu: with «Сума» off it is the only number of an account row
const BALANCE_FIELDS = [
    "opening_dr", "opening_cr", "closing_dr", "closing_cr",
    "opening_qty_dr", "opening_qty_cr", "closing_qty_dr", "closing_qty_cr",
];
const TURNOVER_FIELDS = ["turnover_dr", "turnover_cr", "turnover_qty_dr", "turnover_qty_cr"];
let show_header_now = null;

frappe.query_reports["Ledger Trial Balance"] = {
    // The shared report shell keeps these settings in a collapsible section and
    // omits the server-generated print header from the screen.
    compact_filters: true,
    hide_screen_header: true,
    filters: [
        {
            fieldname: "variant",
            label: __("Report Variant"),
            fieldtype: "Select",
            options: ["ОСВ", "ОСВ з кількістю і валютами", "ОСВ по рахунках першого рівня"],
            default: "ОСВ",
            on_change: () => {
                // a variant sets its parameters; the main one restores the defaults
                const report = frappe.query_report;
                frappe
                    .call({ method: LTB + "get_variant_values", args: { variant: report.get_filter_value("variant") } })
                    .then((r) => {
                        const values = r.message || {};
                        Promise.all(Object.keys(values).map((k) => report.set_filter_value(k, values[k]))).then(() =>
                            report.refresh()
                        );
                    });
            },
        },
        { fieldname: "date_from", label: __("Period Start"), fieldtype: "Date", reqd: 1,
            default: frappe.datetime.month_start(),
            on_change: () => {
                // BUH-138: a start after the end moves the end to the last day of the start month.
                const report = frappe.query_report;
                frappe.call({
                    method: "beeone_app.ledger.report.ledger_trial_balance.ledger_trial_balance_form.on_filter_change",
                    args: { filters: report.get_filter_values(), name: "date_from" },
                }).then((r) => {
                    const to = (r.message || {}).date_to;
                    if (to && to !== report.get_filter_value("date_to")) {
                        report.set_filter_value("date_to", to).then(() => report.refresh());
                    } else {
                        report.refresh();
                    }
                });
            },
        },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        {
            fieldname: "organizations",
            label: __("Organizations"),
            fieldtype: "MultiSelectList",
            options: "Organization",
            reqd: 1,
            get_data: (text) =>
                frappe.call({
                    method: "beeone_app.ledger.report.ledger_trial_balance.ledger_trial_balance.get_organization_choices",
                    args: { txt: text || "" },
                }).then((r) => r.message || []),
        },
        {
            fieldname: "detail_level",
            label: __("Detail Level"),
            fieldtype: "Select",
            options: ["Рахунки", "Рахунки і субрахунки"],
            default: "Рахунки і субрахунки",
            reqd: 1,
        },
        { fieldname: "expanded_balance", label: __("Expanded Balance"), fieldtype: "Check", default: 1, compact: true },
        { fieldname: "off_balance", label: __("Off-Balance Accounts"), fieldtype: "Check", default: 0, compact: true },
        // «Сума» off: only the quantity / the currency amount (at least one indicator stays on, the server says so)
        { fieldname: "with_amount", label: __("With Amount"), fieldtype: "Check", default: 1, compact: true },
        { fieldname: "by_currency", label: __("By Currency"), fieldtype: "Check", default: 0, compact: true },
        { fieldname: "with_quantity", label: __("With Quantity"), fieldtype: "Check", default: 0, compact: true },
        {
            fieldname: "accounts",
            label: __("Accounts"),
            fieldtype: "MultiSelectList",
            options: "Ledger Account",
            get_data: (text) => frappe.db.get_link_options("Ledger Account", text),
        },
        { fieldname: "hide_empty", label: __("Only With Data"), fieldtype: "Check", default: 1 },
        {
            fieldname: "department",
            label: __("Department"),
            fieldtype: "Link",
            options: "Business Unit",
            get_query: () => ({
                query: "beeone_app.ledger.report.ledger_trial_balance.ledger_trial_balance.department_query",
            }),
        },
    ],
    after_datatable_render() {
        if (show_header_now) show_header_now();
    },
    formatter(value, row, column, data, default_formatter) {
        let html = default_formatter(value, row, column, data);
        if (!data || !(data.is_total || data.account_code)) {
            return html;
        }
        const name = column.fieldname;
        const red = (data.red || []).includes(name) || (data.is_total && data.unbalanced);
        if (data.account_code && value) {
            const code = frappe.utils.escape_html(data.account_code);
            if (BALANCE_FIELDS.includes(name)) {
                html = `<a class="ltb-drill" data-kind="balance" data-account="${code}">${html}</a>`;
            } else if (TURNOVER_FIELDS.includes(name)) {
                html = `<a class="ltb-drill" data-kind="turnover" data-account="${code}">${html}</a>`;
            }
        }
        if (data.indent && name === "account") {
            // inline-block: a group row of the second level (it has subaccounts of the third) wraps its text in a block
            html = `<span style="display: inline-block; padding-left: ${data.indent * 16}px">${html}</span>`;
        }
        if (red) {
            const hint = frappe.utils.escape_html(data.hint || "");
            html = `<span style="color: red" title="${hint}">${html}</span>`;
        }
        return html;
    },
    // a double click on an account row: ОСВ по рахунку, картка, аналіз, обороти по місяцях і по днях
    drill_menu(report, row) {
        return row && row.account_code && !row.is_total ? drill_items(report, row.account_code) : null;
    },
    onload(report) {
        report.page.add_inner_button(__("Excel"), () => export_file(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => export_file(report, "pdf"), __("Export"));
        // a click on a sum opens the same menu as a double click on the row (as in 1C)
        report.page.main.off("click", "a.ltb-drill").on("click", "a.ltb-drill", (e) => {
            e.preventDefault();
            const account = $(e.currentTarget).attr("data-account");
            const [x, y] = [e.clientX, e.clientY];
            drill_items(report, account).then((items) => beeone.drill.menu(x, y, __("Drill down"), items));
        });
        show_header_now = () =>
            frappe.call({ method: LTB + "get_header", args: { filters: report.get_values() } }).then((r) => {
                const h = r.message || {};
                report.page.set_title(h.title || __("Ledger Trial Balance"));
                report.page.set_title_sub((h.lines || []).join(" · "));
            });
        // Quick period choice: month, quarter, year, year to date.
        const set = (preset) =>
            frappe
                .call({
                    method: "beeone_app.ledger.report.ledger_trial_balance.ledger_trial_balance_form.period_preset",
                    args: { preset },
                })
                .then((r) => report.set_filter_value(r.message).then(() => report.refresh()));
        const group = __("Quick Period");
        report.page.add_inner_button(__("Month"), () => set("month"), group);
        report.page.add_inner_button(__("Quarter"), () => set("quarter"), group);
        report.page.add_inner_button(__("Year"), () => set("year"), group);
        report.page.add_inner_button(__("Year to Date"), () => set("year_to_date"), group);
    },
};

function drill_items(report, account) {
    return frappe
        .call({ method: LTB + "drill_menu", args: { filters: report.get_values(), account } })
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
}

function export_file(report, file_type) {
    open_url_post(frappe.request.url, { cmd: LTB + "export_file", filters: JSON.stringify(report.get_values()), file_type });
}
