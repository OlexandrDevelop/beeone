// GRO-347: filter defaults and the lender -> loan dependency.
frappe.query_reports["Loans Report"] = {
    filters: [
        {
            fieldname: "organization",
            label: __("Organization"),
            fieldtype: "Link",
            options: "Organization",
            reqd: 1,
            default: frappe.boot.hivefirm_default_organization || undefined,
        },
        {
            fieldname: "date_from",
            label: __("Period From"),
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.year_start(),
        },
        {
            fieldname: "date_to",
            label: __("Period To"),
            fieldtype: "Date",
            reqd: 1,
            default: frappe.datetime.get_today(),
        },
        {
            fieldname: "lender",
            label: __("Lender"),
            fieldtype: "Link",
            options: "Counterparty",
            on_change() {
                const report = frappe.query_report;
                const lender = report.get_filter_value("lender");
                const loan = report.get_filter_value("loan");
                if (!loan || !lender) return report.refresh();
                frappe.db.get_value("Loan", loan, "lender").then((r) => {
                    if (!r.message || r.message.lender !== lender) report.set_filter_value("loan", "");
                    report.refresh();
                });
            },
        },
        {
            fieldname: "loan",
            label: __("Loan"),
            fieldtype: "Link",
            options: "Loan",
            get_query() {
                const report = frappe.query_report;
                const filters = { deletion_mark: 0 };
                for (const key of ["organization", "lender", "loan_kind"]) {
                    const value = report.get_filter_value(key);
                    if (value) filters[key] = value;
                }
                return { filters };
            },
        },
        {
            fieldname: "loan_kind",
            label: __("Loan Kind"),
            fieldtype: "Select",
            options: ["", "bank_credit", "loan", "repayable_aid"].map((v) => ({ value: v, label: v ? __(frappe.model.unscrub(v)) : "" })),
        },
        {
            fieldname: "open_only",
            label: __("Open Only"),
            fieldtype: "Check",
            default: 1,
        },
    ],
};
