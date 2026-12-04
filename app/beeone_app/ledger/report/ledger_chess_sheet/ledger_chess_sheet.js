// BUH-240: parameters, variants, grey diagonal, cell drill-down and export of the chess sheet.
const CHESS = "beeone_app.ledger.report.ledger_chess_sheet.ledger_chess_sheet.";
let chess_header_now = null;

frappe.query_reports["Ledger Chess Sheet"] = {
    filters: [
        {
            fieldname: "variant",
            label: __("Variant"),
            fieldtype: "Select",
            options: [
                { value: "main", label: __("Ledger Chess Sheet") },
                { value: "by_subaccount", label: __("By Subaccounts") },
            ],
            default: "main",
        },
        { fieldname: "date_from", label: __("Period Start"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
        { fieldname: "date_to", label: __("Period End"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        {
            fieldname: "organizations",
            label: __("Organizations"),
            fieldtype: "MultiSelectList",
            options: "Organization",
            reqd: 1,
            get_data: (text) => frappe.call({ method: CHESS + "get_organization_choices", args: { txt: text || "" } }).then((r) => r.message || []),
        },
        {
            fieldname: "accounts",
            label: __("Accounts"),
            fieldtype: "MultiSelectList",
            options: "Ledger Account",
            get_data: (text) => frappe.db.get_link_options("Ledger Account", text),
        },
        {
            fieldname: "account_level",
            label: __("Account Level"),
            fieldtype: "Select",
            options: ["Рахунок", "Субрахунок"],
            default: "Рахунок",
            reqd: 1,
        },
        { fieldname: "off_balance", label: __("Off-Balance"), fieldtype: "Check", default: 0 },
    ],
    after_datatable_render() {
        if (chess_header_now) chess_header_now();
    },
    formatter(value, row, column, data, default_formatter) {
        let html = default_formatter(value, row, column, data);
        if (!data || value === null || value === undefined || !String(column.fieldname).startsWith("cr:")) return html;
        const style = data.diagonal === column.fieldname ? ' style="background: #d9d9d9"' : "";
        const code = column.fieldname.slice(3);
        if (data.dr_code) {
            html = `<a class="cs-cell" data-dr="${frappe.utils.escape_html(data.dr_code)}" data-cr="${frappe.utils.escape_html(code)}">${html}</a>`;
        }
        return `<span${style}>${html}</span>`;
    },
    onload(report) {
        report.page.add_inner_button(__("Excel"), () => chess_export(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => chess_export(report, "pdf"), __("Export"));
        report.page.main.off("click", "a.cs-cell").on("click", "a.cs-cell", (e) => {
            const el = $(e.currentTarget);
            frappe
                .call({
                    method: CHESS + "get_cell_filters",
                    args: { account_dr: el.attr("data-dr"), account_cr: el.attr("data-cr"), filters: report.get_values() },
                })
                .then((r) => {
                    frappe.route_options = r.message;
                    frappe.set_route("query-report", "Ledger Journal");
                });
        });
        chess_header_now = () =>
            frappe.call({ method: CHESS + "get_header", args: { filters: report.get_values() } }).then((r) => {
                report.page.set_title((r.message || {}).title || __("Ledger Chess Sheet"));
            });
    },
};

function chess_export(report, file_type) {
    open_url_post(frappe.request.url, { cmd: CHESS + "export_file", filters: JSON.stringify(report.get_values()), file_type });
}
