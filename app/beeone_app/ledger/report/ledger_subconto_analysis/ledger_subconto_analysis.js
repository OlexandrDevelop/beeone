// BUH-247: parameters, variants and drill-down of the ledger subconto analysis.
const LSA = "beeone_app.ledger.report.ledger_subconto_analysis.ledger_subconto_analysis";
const LSA_FORM = "beeone_app.ledger.report.ledger_subconto_trial_balance.ledger_subconto_trial_balance_form";

frappe.query_reports["Ledger Subconto Analysis"] = {
    filters: [
        {
            fieldname: "date_from", label: __("Period Start"), fieldtype: "Date", reqd: 1,
            default: frappe.datetime.month_start(),
            on_change: () => {
                const report = frappe.query_report;
                frappe
                    .call({ method: `${LSA_FORM}.on_filter_change`, args: { filters: report.get_values(), name: "date_from" } })
                    .then((r) => {
                        const res = r.message || {};
                        if (res.date_to) report.set_filter_value({ date_to: res.date_to });
                    });
            },
        },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        {
            fieldname: "organizations", label: __("Organizations"), fieldtype: "MultiSelectList", options: "Organization", reqd: 1,
            get_data: (text) =>
                frappe.call({ method: `${LSA}.get_organization_choices`, args: { txt: text || "" } }).then((r) => r.message || []),
        },
        {
            fieldname: "subconto_kind", label: __("Subconto Kind"), fieldtype: "Link", options: "Subconto Kind", reqd: 1,
            on_change: () => frappe.query_report.set_filter_value({ subconto_values: null, accounts: [] }),
        },
        { fieldname: "subconto_values", label: __("Subconto Values"), fieldtype: "Code", options: "JSON" },
        {
            fieldname: "accounts", label: __("Accounts"), fieldtype: "MultiSelectList", options: "Ledger Account",
            get_data: (text) =>
                frappe
                    .call({
                        method: `${LSA}.get_account_choices`,
                        args: { subconto_kind: frappe.query_report.get_filter_value("subconto_kind"), txt: text || "" },
                    })
                    .then((r) => r.message || []),
        },
        {
            fieldname: "detail", label: __("Detail"), fieldtype: "Select", reqd: 1, default: "Рахунки",
            options: ["Без деталізації", "Рахунки", "Рахунки і кор. рахунки"],
        },
    ],

    onload: (report) => {
        frappe.call({ method: `${LSA}.get_variants` }).then((r) => {
            (r.message || []).forEach((variant) => {
                report.page.add_inner_button(__(variant), () =>
                    frappe.call({ method: `${LSA}.get_variant_filters`, args: { variant } }).then((res) => {
                        report.set_filter_value(res.message || {});
                        report.refresh();
                    })
                );
            });
        });
        // drill-down: value → subconto card, account → account card, correspondent account → journal
        $(report.page.main).on("click", ".hf-drill", function () {
            const target = $(this).data("drill");
            if (!target) return;
            frappe.route_options = target.filters;
            frappe.set_route("query-report", target.report);
        });
    },

    formatter: (value, row, column, data, default_formatter) => {
        value = default_formatter(value, row, column, data);
        if (column.fieldname === "label" && data && data.drill) {
            const drill = frappe.utils.escape_html(JSON.stringify(data.drill));
            value = `<a class="hf-drill" data-drill="${drill}">${value}</a>`;
        }
        return value;
    },
};
