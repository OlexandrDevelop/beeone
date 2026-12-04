// BUH-010: parameters of the ledger journal; BUH-131: variants, drill-down to the account card, header, Excel/PDF.
const LJ = "beeone_app.ledger.report.ledger_journal.ledger_journal.";
let show_header_now = null;

frappe.query_reports["Ledger Journal"] = {
    filters: [
        {
            fieldname: "variant",
            label: __("Variant"),
            fieldtype: "Select",
            options: [
                { value: "main", label: __("Ledger Journal") },
                { value: "by_document", label: __("By Documents") },
                { value: "manual", label: __("Manual Entries") },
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
            get_data: (text) =>
                frappe.call({
                    method: "beeone_app.ledger.report.ledger_journal.ledger_journal.get_organization_choices",
                    args: { txt: text || "" },
                }).then((r) => r.message || []),
        },
        {
            fieldname: "account_dr",
            label: __("Debit Account"),
            fieldtype: "MultiSelectList",
            options: "Ledger Account",
            get_data: (text) => frappe.db.get_link_options("Ledger Account", text),
        },
        {
            fieldname: "account_cr",
            label: __("Credit Account"),
            fieldtype: "MultiSelectList",
            options: "Ledger Account",
            get_data: (text) => frappe.db.get_link_options("Ledger Account", text),
        },
        {
            fieldname: "registrar_type",
            label: __("Document Type"),
            fieldtype: "Link",
            options: "DocType",
            get_query: () => ({
                query: "beeone_app.ledger.report.ledger_journal.ledger_journal.registrar_type_query",
            }),
        },
        { fieldname: "registrar", label: __("Document"), fieldtype: "Dynamic Link", options: "registrar_type" },
        { fieldname: "rule_code", label: __("Rule Code"), fieldtype: "Data" },
        { fieldname: "manual_only", label: __("Manual Only"), fieldtype: "Check", default: 0 },
        { fieldname: "subconto_value", label: __("Subconto Value"), fieldtype: "Data" },
        { fieldname: "limit", label: __("Row Limit"), fieldtype: "Int", reqd: 1, default: 5000 },
    ],
    after_datatable_render() {
        if (show_header_now) show_header_now();
    },
    // account codes drill down to the account card for the period of the report
    formatter(value, row, column, data, default_formatter) {
        let html = default_formatter(value, row, column, data);
        if (data && column.fieldname === "amount" && flt(data.amount) < 0) {
            html = `<span style="color: red">${html}</span>`;
        }
        if (!data || !value || !["account_dr", "account_cr"].includes(column.fieldname)) return html;
        return `<a class="lj-account" data-account="${frappe.utils.escape_html(value)}">${html}</a>`;
    },
    onload(report) {
        report.page.add_inner_button(__("Excel"), () => export_file(report, "xlsx"), __("Export"));
        report.page.add_inner_button(__("PDF"), () => export_file(report, "pdf"), __("Export"));
        report.page.main.off("click", "a.lj-account").on("click", "a.lj-account", (e) => {
            const account = $(e.currentTarget).attr("data-account");
            frappe
                .call({ method: LJ + "get_account_card_filters", args: { account, filters: report.get_values() } })
                .then((r) => {
                    frappe.route_options = r.message;
                    frappe.set_route("query-report", "Ledger Account Card");
                });
        });
        const show_header = () =>
            frappe.call({ method: LJ + "get_header", args: { filters: report.get_values() } }).then((r) => {
                const h = r.message || {};
                report.page.set_title(h.title || __("Ledger Journal"));
                report.page.set_title_sub((h.lines || []).join(" · "));
            });
        show_header_now = show_header;
        const apply_state = () =>
            frappe
                .call({
                    method: "beeone_app.ledger.report.ledger_journal.ledger_journal_form.params_state",
                    args: { filters: report.get_values() },
                })
                .then((r) => {
                    Object.entries(r.message || {}).forEach(([name, state]) => {
                        const f = report.get_filter(name);
                        if (!f) return;
                        f.df.read_only = state.read_only;
                        f.refresh();
                    });
                });
        const registrar = report.get_filter("registrar");
        if (!registrar || !registrar.df) return;
        registrar.df.onchange = apply_state;
        // opened from the document movements or a closing step: filters come in route options
        if (frappe.route_options && frappe.route_options.registrar) setTimeout(apply_state, 0);
    },
};

function export_file(report, file_type) {
    open_url_post(frappe.request.url, { cmd: LJ + "export_file", filters: JSON.stringify(report.get_values()), file_type });
}
