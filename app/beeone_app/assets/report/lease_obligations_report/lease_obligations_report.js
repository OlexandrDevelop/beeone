// MAI-035: Lease Obligations Report — defaults, variants, red overdue payment, drill-down to the 531 account card.
const CARD_FILTERS = "beeone_app.assets.report.lease_obligations_report.lease_obligations_report.card_filters";

frappe.query_reports["Lease Obligations Report"] = {
    formatter(value, row, column, data, default_formatter) {
        let text = default_formatter(value, row, column, data);
        if (!data) return text;
        const name = column.fieldname;
        if (name === "lease" && data.lease_name) {
            text = `<a href="#" class="lease-open" data-lease="${frappe.utils.escape_html(data.lease_name)}">${text}</a>`;
        } else if (name === "liability_balance" && data.lease_name && data.lease_kind === "finance") {
            text = `<a href="#" class="lease-card" data-lease="${frappe.utils.escape_html(data.lease_name)}">${text}</a>`;
        } else if ((name === "next_payment_date" || name === "next_payment_amount") && data.overdue) {
            text = `<span style="color: red">${text}</span>`;
        }
        return data.bold ? `<b>${text}</b>` : text;
    },
    onload(report) {
        report.set_filter_value("report_date", frappe.datetime.get_today());
        $(report.page.main).on("click", "a.lease-open", function (e) {
            e.preventDefault();
            frappe.set_route("Form", "Lease Agreement", $(this).data("lease"));
        });
        $(report.page.main).on("click", "a.lease-card", function (e) {
            e.preventDefault();
            const lease = $(this).data("lease");
            frappe
                .call({
                    method: CARD_FILTERS,
                    args: { lease, report_date: report.get_filter_value("report_date") },
                })
                .then((r) => {
                    if (!r.message) return;
                    frappe.route_options = r.message;
                    frappe.set_route("query-report", "Ledger Account Card");
                });
        });
    },
};
