// VZR-036: Returnable Packaging Report: first of the month default, packaging-only item choice,
// double click on the amount opens the register rows (registrars) behind it.
frappe.query_reports["Returnable Packaging Report"] = {
    filters: [
        { fieldname: "organization", label: __("Organization"), fieldtype: "Link", options: "Organization", reqd: 1,
          default: frappe.defaults.get_user_default("Company") },
        { fieldname: "date_from", label: __("Period From"), fieldtype: "Date", reqd: 1,
          default: frappe.datetime.month_start() },
        { fieldname: "date_to", label: __("Period To"), fieldtype: "Date", reqd: 1,
          default: frappe.datetime.get_today() },
        { fieldname: "variant", label: __("Report Variant"), fieldtype: "Select",
          options: ["", "Our Packaging At Customers", "Suppliers Packaging"],
          on_change: (report) => {
              const direction = { "Our Packaging At Customers": "ours_at_counterparty",
                                  "Suppliers Packaging": "counterparty_at_us" }[report.get_filter_value("variant")] || "";
              report.set_filter_value("direction", direction);
          } },
        { fieldname: "direction", label: __("Packaging Direction"), fieldtype: "Select",
          options: ["", "ours_at_counterparty", "counterparty_at_us"] },
        { fieldname: "counterparty", label: __("Counterparty"), fieldtype: "Link", options: "Counterparty" },
        { fieldname: "item", label: __("Packaging"), fieldtype: "Link", options: "Item",
          get_query: () => ({ filters: { is_returnable_packaging: 1 } }) },
        { fieldname: "by_contract", label: __("By Contract"), fieldtype: "Check", default: 0 },
    ],
    tree: true,
    name_field: "name",
    initial_depth: 2,
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (data && data.is_group) value = `<b>${value}</b>`;
        return value;
    },
    onload(report) {
        // double click on the amount opens the register rows (registrar documents) up to date_to
        report.page.wrapper.on("dblclick", ".dt-cell", function () {
            const col = report.columns[$(this).data("col-index") - 1];
            const row = report.data[$(this).data("row-index")];
            if (!col || col.fieldname !== "amount" || !row) return;
            const filters = { organization: report.get_filter_value("organization"),
                              posting_date: ["<=", report.get_filter_value("date_to")] };
            ["direction", "counterparty", "item"].forEach((f) => { if (row[f]) filters[f] = row[f]; });
            frappe.set_route("List", "Returnable Packaging", "Report", filters);
        });
    },
};
