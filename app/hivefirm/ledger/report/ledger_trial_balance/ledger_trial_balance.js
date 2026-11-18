// BUH-012: parameters of the ledger trial balance.
frappe.query_reports["Ledger Trial Balance"] = {
    filters: [
        { fieldname: "date_from", label: __("Period Start"), fieldtype: "Date", reqd: 1,
            default: frappe.datetime.month_start(),
            on_change: () => {
                // BUH-138: a start after the end moves the end to the last day of the start month.
                const report = frappe.query_report;
                frappe.call({
                    method: "hivefirm.ledger.report.ledger_trial_balance.ledger_trial_balance_form.on_filter_change",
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
                    method: "hivefirm.ledger.report.ledger_trial_balance.ledger_trial_balance.get_organization_choices",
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
        { fieldname: "expanded_balance", label: __("Expanded Balance"), fieldtype: "Check", default: 1 },
        { fieldname: "off_balance", label: __("Off-Balance Accounts"), fieldtype: "Check", default: 0 },
        { fieldname: "by_currency", label: __("By Currency"), fieldtype: "Check", default: 0 },
        { fieldname: "with_quantity", label: __("With Quantity"), fieldtype: "Check", default: 0 },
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
                query: "hivefirm.ledger.report.ledger_trial_balance.ledger_trial_balance.department_query",
            }),
        },
    ],
    onload(report) {
        // Quick period choice: month, quarter, year, year to date.
        const set = (preset) =>
            frappe
                .call({
                    method: "hivefirm.ledger.report.ledger_trial_balance.ledger_trial_balance_form.period_preset",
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
