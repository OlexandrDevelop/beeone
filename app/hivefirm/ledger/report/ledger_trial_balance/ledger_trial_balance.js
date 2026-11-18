// BUH-012: parameters of the ledger trial balance.
frappe.query_reports["Ledger Trial Balance"] = {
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
        const set = (from, to) => {
            report.set_filter_value({ date_from: from, date_to: to });
            report.refresh();
        };
        const today = frappe.datetime.get_today();
        const year = today.slice(0, 4);
        const q = Math.floor((parseInt(today.slice(5, 7), 10) - 1) / 3);
        const qStart = `${year}-${String(q * 3 + 1).padStart(2, "0")}-01`;
        const group = __("Quick Period");
        report.page.add_inner_button(__("Month"), () => set(frappe.datetime.month_start(), frappe.datetime.month_end()), group);
        report.page.add_inner_button(__("Quarter"), () => set(qStart, frappe.datetime.add_days(frappe.datetime.add_months(qStart, 3), -1)), group);
        report.page.add_inner_button(__("Year"), () => set(`${year}-01-01`, `${year}-12-31`), group);
        report.page.add_inner_button(__("Year to Date"), () => set(`${year}-01-01`, today), group);
    },
};
