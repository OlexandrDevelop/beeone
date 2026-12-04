// BUH-248: parameters, variants and drill-down of the ledger subconto card.
const LSC = "beeone_app.ledger.report.ledger_subconto_card.ledger_subconto_card";

frappe.query_reports["Ledger Subconto Card"] = {
    filters: [
        { fieldname: "date_from", label: __("Period From"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start() },
        { fieldname: "date_to", label: __("Period To"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end() },
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1 },
        { fieldname: "subconto_filters", label: __("Subconto Filters"), fieldtype: "Code", options: "JSON", reqd: 1 },
        { fieldname: "accounts", label: __("Accounts"), fieldtype: "MultiSelectList", options: "Ledger Account",
            get_data: (text) => frappe.db.get_link_options("Ledger Account", text) },
        { fieldname: "limit", label: __("Row Limit"), fieldtype: "Int", default: 5000, reqd: 1 },
    ],
    formatter(value, row, column, data, default_formatter) {
        let text = default_formatter(value, row, column, data);
        if (!data || column.fieldname !== "registrar" || !data.registrar_type || !data.registrar_name) return text;
        const doctype = frappe.utils.escape_html(data.registrar_type);
        const name = frappe.utils.escape_html(data.registrar_name);
        return (
            `<a href="#" class="card-drill-registrar" data-doctype="${doctype}" data-name="${name}">${text}</a> ` +
            `<a href="#" class="card-drill-movements" data-doctype="${doctype}" data-name="${name}" title="${__("Document Movements")}">&#9776;</a>`
        );
    },
    onload(report) {
        [
            ["counterparty", __("Counterparty Card")],
            ["employee", __("Employee Card")],
        ].forEach(([variant, label]) => {
            report.page.add_inner_button(label, () =>
                frappe
                    .call({ method: `${LSC}.variant_filters`, args: { variant, filters: report.get_values() } })
                    .then((r) => {
                        report.set_filter_value("subconto_filters", JSON.stringify(r.message || []));
                        report.refresh();
                    })
            );
        });
        $(report.page.main).on("click", "a.card-drill-registrar", function (e) {
            e.preventDefault();
            frappe
                .call({
                    method: `${LSC}.drill_registrar`,
                    args: { registrar_type: $(this).data("doctype"), registrar: $(this).data("name") },
                })
                .then((r) => r.message && frappe.set_route("Form", r.message.doctype, r.message.name));
        });
        $(report.page.main).on("click", "a.card-drill-movements", function (e) {
            e.preventDefault();
            frappe
                .call({
                    method: `${LSC}.drill_movements`,
                    args: { registrar_type: $(this).data("doctype"), registrar: $(this).data("name") },
                })
                .then((r) => {
                    if (!r.message) return;
                    frappe.route_options = r.message;
                    frappe.set_route("List", "Ledger Entry", "Report");
                });
        });
    },
};
